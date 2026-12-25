"""Pose's numpy judge (`wl_xspectator.poseref`) and the truth file (`wl_xspectator.truth`), held to tests/golden/pose-v1/.

The C++ halves of the shared tests are in tests/cpp/pose_test.cpp; both read the same golden files, which
tools/make_fixture_net.py writes (its network part on a development machine with PyTorch, never in CI).
"""

from __future__ import annotations

import dataclasses
import json
import math
import re
import struct
from pathlib import Path

import numpy as np
import pytest

import make_fixture_net as fixture
from wl_xspectator import poseref, truth

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = ROOT / "tests" / "golden" / "pose-v1"
FACTS = poseref.load_model(GOLDEN)


def _heat_loc():
    return fixture.golden_outputs(GOLDEN)


def test_the_judges_golden_files_are_the_codes_own():
    """Everything numpy makes from the frames and the golden outputs is what is committed (the network's part needs
    PyTorch and is checked by `make_fixture_net.py --check` on a development machine)."""
    assert fixture.check(GOLDEN, network_part=False) == []


def test_golden_keypoints_differ_only_in_the_last_digits():
    """Another processor's last float32 digit passes; a moved keypoint, a changed likelihood or name does not."""
    text = (GOLDEN / "keypoints.json").read_bytes()

    def changed(change):
        d = json.loads(text)
        change(d["slots"][1])
        return json.dumps(d).encode()

    def add(axis, by):
        return lambda slot: slot["keypoints"][2].__setitem__(axis, slot["keypoints"][2][axis] + by)

    assert fixture.same_keypoints(text, changed(add(2, 6e-8)))
    assert not fixture.same_keypoints(text, changed(add(2, 1e-5)))
    assert not fixture.same_keypoints(text, changed(add(0, 1e-5)))
    assert not fixture.same_keypoints(text, changed(lambda slot: slot.update(role="other")))
    assert not fixture.same_keypoints(text, changed(lambda slot: slot["keypoints"].pop()))


def test_cpp_and_python_make_the_same_keypoints():
    """Python half: from the golden heatmaps, the judge gives keypoints.json, which pose_test.cpp holds C++ to
    (1e-4 px, 1e-6 in likelihood)."""
    heat, loc = _heat_loc()
    want = json.loads((GOLDEN / "keypoints.json").read_text())
    assert want["frame"] == [fixture.FRAME_W, fixture.FRAME_H]
    for k, slot in enumerate(want["slots"]):
        assert (slot["role"], tuple(slot["names"])) == (FACTS.slots[k].role, FACTS.slots[k].names)
        got = poseref.keypoints(heat[k], loc[k], FACTS, k, (fixture.FRAME_W, fixture.FRAME_H))
        expected = np.array(slot["keypoints"])
        assert np.abs(got[:, :2] - expected[:, :2]).max() <= 1e-4
        assert np.abs(got[:, 2] - expected[:, 2]).max() <= 1e-6


#: Each test size with its factors back, worked by hand: s = min(64 / h, 96 / w), the image int(w s) x int(h s).
#: The last scales x and y back differently: s = 0.96, so 100 x 60 becomes 96 x 57 (57.6 truncated).
BACK = {(192, 120): (2.0, 2.0), (1920, 1200): (20.0, 20.0), (100, 60): (100 / 96, 60 / 57)}


def _peak(facts, slot, place, size):
    """One peak at a known cell with a known refinement, and DeepLabCut's formula for where it is
    (models/predictors/single_predictor.py; data/postprocessor.py RescaleAndOffset)."""
    k, hh, hw = len(facts.bodyparts), facts.heatmap_height, facts.heatmap_width
    s = facts.slots[slot]
    which = place % len(s.names)
    channel = s.channels[which]
    cx, cy = (place * 5) % hw, (place * 3) % hh
    dx, dy = -3.8 + 0.4 * place, 3.7 - 0.37 * place
    heat = np.full((k, hh, hw), -2.0, np.float32)
    loc = np.full((2 * k, hh, hw), 0.25, np.float32)
    heat[channel, cy, cx] = 1.5
    flat = (cy * hw + cx + 1) % (hh * hw)
    heat[channel].flat[flat] = 1.25  # a runner-up next to it, never chosen
    loc[2 * channel, cy, cx] = dx / facts.locref_scale
    loc[2 * channel + 1, cy, cx] = dy / facts.locref_scale
    back_x, back_y = BACK[size]
    locx = float(np.float32(dx / facts.locref_scale)) * facts.locref_scale
    locy = float(np.float32(dy / facts.locref_scale)) * facts.locref_scale
    want_x = (cx * facts.stride + facts.stride / 2 + locx) * back_x
    want_y = (cy * facts.stride + facts.stride / 2 + locy) * back_y
    return heat, loc, which, want_x, want_y


@pytest.mark.parametrize("sigmoid", [True, False])
@pytest.mark.parametrize("size", [(192, 120), (1920, 1200), (100, 60)])  # the last: x and y scale differently
def test_a_peak_placed_at_a_known_place_is_found_there(sigmoid, size):
    """20 places, under both of DeepLabCut's likelihood settings (the class defaults; the head config's), within
    1e-3 px of the cited formula."""
    import dataclasses

    facts = dataclasses.replace(FACTS, apply_sigmoid=sigmoid, clip_scores=not sigmoid)
    for place in range(20):
        slot = place % poseref.BATCH
        heat, loc, which, want_x, want_y = _peak(facts, slot, place, size)
        got = poseref.keypoints(heat, loc, facts, slot, size)
        assert abs(got[which, 0] - want_x) <= 1e-3 and abs(got[which, 1] - want_y) <= 1e-3, place
        want_l = np.float32(1) / (np.float32(1) + np.exp(np.float32(-1.5))) if sigmoid else np.float32(1)
        assert got[which, 2] == pytest.approx(want_l, abs=1e-7)
        # Every other keypoint of the slot sees only the flat -2: its first cell, and its own score.
        flat = (facts.stride / 2 + 0.25 * facts.locref_scale)
        flat_l = np.float32(1) / (np.float32(1) + np.exp(np.float32(2))) if sigmoid else np.float32(0)
        for i in range(len(got)):
            if i != which:
                assert got[i, 0] == pytest.approx(flat * BACK[size][0], abs=1e-3)
                assert got[i, 1] == pytest.approx(flat * BACK[size][1], abs=1e-3)
                assert got[i, 2] == pytest.approx(flat_l, abs=1e-7)


def test_a_nan_channel_is_not_measured():
    heat, loc = _heat_loc()
    heat = heat[0].copy()
    heat[FACTS.slots[0].channels[1], 3, 4] = np.nan
    got = poseref.keypoints(heat, loc[0], FACTS, 0, (192, 120))
    assert np.isnan(got[1, :2]).all() and got[1, 2] == 0
    assert np.isfinite(got[[0, 2, 3]]).all()


def test_preprocessing_matches_the_judge():
    """Python half: the judge's input for each golden frame is the committed one (pose_test.cpp holds C++ to the same
    files, 1e-6); and, apart from the judge's own code, what DeepLabCut's transforms say it must be."""
    images = fixture.frames()
    batch = np.fromfile(GOLDEN / "preprocessed_192x120.bin", "<f4").reshape(poseref.BATCH, 3, 64, 96)
    for k in range(poseref.BATCH):
        assert np.abs(poseref.preprocess(images[k], FACTS) - batch[k]).max() <= 1e-6
    big = np.fromfile(GOLDEN / "preprocessed_1920x1200.bin", "<f4").reshape(3, 64, 96)
    assert np.abs(poseref.preprocess(fixture.big_frame(), FACTS) - big).max() <= 1e-6

    mean = np.float32(FACTS.mean) * np.float32(255)
    scale = np.reciprocal(np.float32(FACTS.std) * np.float32(255), dtype=np.float32)
    normalize = lambda pixel: (pixel.astype(np.float32)[None] - mean[:, None, None]) * scale[:, None, None]  # noqa: E731

    # At the network's own size nothing is resized: Normalize alone (albumentations' normalize, in float32).
    crop = images[0][:64, :96]
    small = np.fromfile(GOLDEN / "preprocessed_96x64.bin", "<f4").reshape(3, 64, 96)
    assert np.array_equal(small, normalize(crop))
    # Halved, 192 x 120 is 96 x 60: each value the mean of a 2 x 2 block, then four rows of padding at 0.
    halved = images[1].astype(np.float64).reshape(60, 2, 96, 2).mean(axis=(1, 3))
    assert np.abs(batch[1][:, :60] - normalize(halved)).max() <= 1e-6
    assert np.array_equal(batch[1][:, 60:], np.broadcast_to(normalize(np.zeros((4, 96)))[:, :, :], (3, 4, 96)))
    # Doubled from 48 x 32: destination d samples (d + 0.5) / 2 - 0.5, so the first row and column are the edge's own.
    up = np.fromfile(GOLDEN / "preprocessed_48x32.bin", "<f4").reshape(3, 64, 96)
    assert np.abs(poseref.preprocess(images[0][:32, :48], FACTS) - up).max() <= 1e-6
    src = images[0][:32, :48].astype(np.float64)
    at = np.clip((np.arange(96) + 0.5) / 2 - 0.5, 0, 47)
    i0 = np.floor(at).astype(int)
    f = at - i0
    row = (1 - f) * src[0, i0] + f * src[0, np.minimum(i0 + 1, 47)]
    assert np.abs(up[:, 0] - normalize(row[None])[:, 0]).max() <= 1e-6
    # 1920 x 1200 to 96 x 60: every sample half way between two pixels 20 apart, plus 9.5.
    frame = fixture.big_frame().astype(np.float64)
    taps = np.arange(60) * 20 + 9, np.arange(96) * 20 + 9
    sampled = 0.25 * sum(frame[np.ix_(taps[0] + a, taps[1] + b)] for a in (0, 1) for b in (0, 1))
    assert np.abs(big[:, :60] - normalize(sampled)).max() <= 1e-6


def test_resizing_keeps_the_ratio_and_scales_back():
    assert poseref.resized((192, 120), FACTS) == poseref.Resized(96, 60, 2.0, 2.0)
    assert poseref.resized((1920, 1200), FACTS) == poseref.Resized(96, 60, 20.0, 20.0)
    assert poseref.resized((96, 64), FACTS) == poseref.Resized(96, 64, 1.0, 1.0)
    assert poseref.resized((60, 100), FACTS) == poseref.Resized(38, 64, 60 / 38, 100 / 64)
    assert poseref.resized((100, 60), FACTS) == poseref.Resized(96, 57, 100 / 96, 60 / 57)  # 57.6, truncated


@pytest.mark.parametrize("field", poseref.FIELDS)
def test_a_model_folder_missing_a_field_is_refused_by_name(tmp_path, field):
    model = json.loads((GOLDEN / "model.json").read_text())
    del model[field]
    (tmp_path / "model.json").write_text(json.dumps(model))
    with pytest.raises(poseref.PoseError, match=f"'{re.escape(field)}' is missing") as refused:
        poseref.load_model(tmp_path)
    assert refused.value.field == field


@pytest.mark.parametrize(
    "field, change",
    [
        ("stride", lambda j: j.update(stride=-8)),
        ("input_width", lambda j: j.update(input_width=96.5)),
        ("channels", lambda j: j.update(channels=2)),
        ("mean", lambda j: j.update(mean=[0.5, 0.5])),
        ("clip_scores", lambda j: j.update(apply_sigmoid=False, clip_scores=False)),
        ("apply_sigmoid", lambda j: j.update(apply_sigmoid=1)),
        ("onnx_from", lambda j: j.update(onnx_from="somewhere")),
        ("starting_model", lambda j: j.update(starting_model="")),
        ("slots", lambda j: j["slots"].pop()),
        ("slots[1].role", lambda j: j["slots"][1].update(role="face_left")),
        ("slots[2].keypoints", lambda j: j["slots"][2]["keypoints"].append("tail")),
        ("bodyparts", lambda j: j["bodyparts"].append("nose")),
        ("bodyparts[0]", lambda j: j["bodyparts"].__setitem__(0, "a_name_of_seventeen")),
        ("version", lambda j: j.update(version="v" * 60)),
        ("extra", lambda j: j.update(extra=1)),
    ],
)
def test_a_wrong_value_is_refused_by_name(tmp_path, field, change):
    model = json.loads((GOLDEN / "model.json").read_text())
    change(model)
    (tmp_path / "model.json").write_text(json.dumps(model))
    with pytest.raises(poseref.PoseError) as refused:
        poseref.load_model(tmp_path)
    assert refused.value.field == field


def test_the_model_folder_contract_lists_every_field():
    """docs/contracts/model-folder.md's table of model.json is the code's list, in its order."""
    text = (ROOT / "docs" / "contracts" / "model-folder.md").read_text()
    listed = re.findall(r"^\| `([a-z_]+)` \|", text, re.M)
    assert tuple(listed) == poseref.FIELDS


def test_the_fixture_model_folder_is_read_whole():
    assert FACTS.model == "fixture@1"
    assert (FACTS.input_width, FACTS.input_height, FACTS.channels) == (96, 64, 3)
    assert FACTS.keypoints == 17 and FACTS.offset(3) == 11
    assert FACTS.slots[3].channels == (FACTS.bodyparts.index("hand_r"), FACTS.bodyparts.index("hand_l"))


def test_the_truth_file_round_trips():
    small = fixture.small_truth()
    data = truth.encode(small)
    assert data == (GOLDEN / "truth.bin").read_bytes()
    back = truth.decode(data)
    assert back.first_trigger == 7 and back.slots == small.slots and back.sets == 3
    assert np.array_equal(back.x, small.x) and np.array_equal(back.y, small.y)
    assert np.array_equal(back.visible, small.visible)
    assert np.array_equal(back.head, small.head, equal_nan=True) and np.isnan(back.head[1]).all()


def test_a_run_with_no_head_says_so_in_every_set():
    """The puppet of `simrig` has no head in 3D: NaN, never a head at 0."""
    back = truth.decode(truth.encode(dataclasses.replace(fixture.small_truth(), head=None)))
    assert back.head.shape == (3, 6) and np.isnan(back.head).all()


@pytest.mark.parametrize("bad", [np.zeros((2, 6)), np.array([[0, 0, 0, 0, 0, np.nan]] * 3), np.full((3, 6), np.inf)])
def test_a_head_half_known_is_not_written(bad):
    with pytest.raises(truth.TruthError) as refused:
        truth.encode(dataclasses.replace(fixture.small_truth(), head=bad))
    assert refused.value.field == "head"


@pytest.mark.parametrize(
    "field, damage",
    [
        ("magic", lambda b: b"Y" + b[1:]),
        ("version", lambda b: b[:4] + b"\x01" + b[5:]),  # the version before
        ("records", lambda b: b[:-1]),
        ("records", lambda b: b[:-28] + b"\x02" + b[-27:]),  # the last keypoint's visible byte, before the head
        ("head", lambda b: b[:-4] + struct.pack("<f", math.nan)),
        ("head", lambda b: b[:-4] + struct.pack("<f", math.inf)),
    ],
)
def test_a_damaged_truth_file_is_refused_by_name(field, damage):
    with pytest.raises(truth.TruthError) as refused:
        truth.decode(damage((GOLDEN / "truth.bin").read_bytes()))
    assert refused.value.field == field


@pytest.mark.parametrize("field, change", [
    ("slots", lambda slots: slots[:-1]),
    ("slots[0].role", lambda slots: (slots[0], (slots[0][0], slots[1][1])) + slots[2:]),
    ("slots[0].role", lambda slots: (("", slots[0][1]),) + slots[1:]),
    ("slots[0].keypoints", lambda slots: ((slots[0][0], ("a", "a")),) + slots[1:]),
    ("slots[0].keypoints", lambda slots: ((slots[0][0], ("n" * 17,)),) + slots[1:]),
    ("slots[0].keypoints", lambda slots: ((slots[0][0], tuple(f"k{i}" for i in range(truth.MAX_KEYPOINTS + 1))),) + slots[1:]),
])
def test_a_truth_with_wrong_slots_is_never_written(field, change):
    good = truth.decode((GOLDEN / "truth.bin").read_bytes())
    with pytest.raises(truth.TruthError) as refused:
        truth.encode(dataclasses.replace(good, slots=change(good.slots)))
    assert refused.value.field == field


def test_the_export_tool_needs_its_offline_tools(tmp_path):
    """tools/export_onnx.py runs on a lab machine with DeepLabCut; here it says what it needs, and writes nothing."""
    import subprocess
    import sys

    found = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "export_onnx.py"), "--model", "x.pt", "--config", "c.yaml",
         "--to", str(tmp_path / "out"), "--frames", str(tmp_path), "--input", "96x64", "--name", "n",
         "--version", "1", "--animal", "shared", "--starting-model", "k", "--slots", str(tmp_path / "s.json")],
        capture_output=True, text=True,
    )
    try:
        import deeplabcut  # noqa: F401
    except ImportError:
        assert found.returncode == 2
        assert "DeepLabCut" in found.stderr
        assert not (tmp_path / "out").exists()
    else:  # pragma: no cover - only on a machine with DeepLabCut
        assert found.returncode != 0
