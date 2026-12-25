"""The simulated rig (`wl_xspectator/simrig.py`): five cameras on one trigger, a puppet that does what its script says,
the truth beside it (`docs/contracts/truth.md`), and frames as `XSFR` records (`docs/contracts/frame-record.md`)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from wl_xspectator import frames, rig, simrig, truth

ROOT = Path(__file__).resolve().parent.parent
SMALL_RIG = ROOT / "tests" / "fixtures" / "rig" / "small.toml"
EXAMPLE_RIG = ROOT / "rig" / "example.toml"
SMALL = rig.load_rig(SMALL_RIG)
FACE, BODY = (0, 1, 4), (2, 3)
SLOTS = 5


def _draw(*events, seconds=1.0, seed=7, rig_=SMALL) -> simrig.SimRun:
    return simrig.draw(simrig.Script(events), rig_, seconds, seed)


def _index(run: simrig.SimRun, slot: int, name: str) -> int:
    """The keypoint's column in the truth's arrays, which run slot after slot in table order."""
    return sum(len(n) for n in run.names[:slot]) + run.names[slot].index(name)


def _sets(run: simrig.SimRun, start_s: float, end_s: float) -> np.ndarray:
    """Which sets fall in [start_s, end_s), by their trigger's time."""
    t = (run.first_trigger + np.arange(run.sets)) / run.rate_hz
    return (t >= start_s) & (t < end_s)


# The run and its truth -------------------------------------------------------------------------------------------------


def test_a_run_has_a_set_per_trigger_and_names_in_table_order():
    run = _draw(seconds=0.5)
    assert (run.rate_hz, run.first_trigger, run.sets, run.triggers) == (100.0, 0, 50, 50)
    assert run.roles == ("face_left", "face_right", "body_left", "body_right", "face_front")
    assert run.names[0] == run.names[1] == run.names[4] == simrig.FACE and run.names[2] == run.names[3] == simrig.BODY
    keypoints = sum(map(len, run.names))
    assert run.x.shape == run.y.shape == run.visible.shape == (50, keypoints)
    assert (run.x.dtype, run.visible.dtype) == (np.float32, np.bool_)
    assert run.present.tolist() == [0b11111] * 50
    assert run.channels == {} and run.barcode.shape == (50,)


def test_the_same_seed_draws_the_same_rig_and_another_seed_another():
    events = (simrig.Event("raise_hand", 0.1, 0.3, side="left"), simrig.Event("blink", 0.2, 0.25))
    one, two, other = _draw(*events, seed=3), _draw(*events, seed=3), _draw(*events, seed=4)
    assert truth.encode(one.truth()) == truth.encode(two.truth())
    assert np.array_equal(one.image(2, 15), two.image(2, 15)) and np.array_equal(one.barcode, two.barcode)
    assert not np.array_equal(one.image(2, 15), other.image(2, 15))
    assert not np.array_equal(one.barcode, other.barcode)
    assert truth.encode(one.truth()) == truth.encode(other.truth())  # where the puppet is follows the script alone


def test_the_truth_file_is_written_by_its_contract(tmp_path):
    run = _draw(simrig.Event("camera_off", 0.0, 0.03, slot=0), simrig.Event("tongue", 0.1, 0.2), seconds=0.3)
    paths = run.write(tmp_path)
    assert sorted(p.name for p in paths) == ["slot0.xsfr", "slot1.xsfr", "slot2.xsfr", "slot3.xsfr", "slot4.xsfr",
                                              "truth.bin"]
    read = truth.read(tmp_path / "truth.bin")
    assert read.first_trigger == run.first_trigger == 0 and read.sets == run.sets == 30
    assert read.slots == tuple(zip(run.roles, run.names))
    assert np.array_equal(read.x, run.x) and np.array_equal(read.y, run.y)
    assert np.array_equal(read.visible, run.visible)
    for slot in range(SLOTS):
        records = list(frames.read(tmp_path / f"slot{slot}.xsfr"))
        assert [r.frame for r in records] == [t for t in range(30) if slot != 0 or t >= 3]
        assert {r.slot for r in records} == {slot}


def test_set_zero_is_the_first_trigger_any_camera_took():
    """The program's set 0 is its first frame of any camera (the plan's Call 8), so the truth starts there."""
    off = [simrig.Event("camera_off", 0.0, 0.05, slot=s) for s in range(SLOTS)]
    run = _draw(*off, simrig.Event("camera_off", 0.0, 0.08, slot=1), seconds=0.5)
    assert (run.first_trigger, run.sets, run.triggers) == (5, 45, 50)
    assert run.truth().first_trigger == 5
    assert run.present[:3].tolist() == [0b11101] * 3 and run.present[3:].tolist() == [0b11111] * 42
    assert run.record(1, 0) is None and run.record(0, 0).frame == 5 and run.record(1, 3).frame == 8
    with pytest.raises(ValueError, match="no camera takes a frame"):
        _draw(*[simrig.Event("camera_off", 0.0, 2.0, slot=s) for s in range(SLOTS)])


def test_the_states_follow_the_script_to_the_set():
    run = _draw(simrig.Event("raise_hand", 0.105, 0.2, side="right"), simrig.Event("mic_off", 0.5, 0.7, channel="MIC2"),
                simrig.Event("lamp_dim", 0.3, 0.4, slot=3), simrig.Event("lamp_dim", 0.6, 0.65),
                simrig.Event("shake", 0.9, 2.0))
    on = {name: np.flatnonzero(state).tolist() for name, state in run.states.items() if state.any()}
    assert on == {"raise_hand_right": list(range(11, 20)), "mic_off_MIC2": list(range(50, 70)),
                  "lamp_dim_3": list(range(30, 40)) + list(range(60, 65)),
                  **{f"lamp_dim_{s}": list(range(60, 65)) for s in (0, 1, 2, 4)}, "shake": list(range(90, 100))}
    assert set(run.states) == {"raise_hand_left", "raise_hand_right", "mouth_open", "tongue", "move", "shake", "blink",
                               "mic_off_MIC", "mic_off_MIC2", *(f"camera_off_{s}" for s in range(SLOTS)),
                               *(f"lamp_dim_{s}" for s in range(SLOTS))}
    assert all(state.shape == (run.sets,) and state.dtype == np.bool_ for state in run.states.values())


# The puppet ------------------------------------------------------------------------------------------------------------


def test_each_visible_keypoint_is_its_disc_and_a_hidden_one_is_not_drawn():
    run = _draw(simrig.Event("tongue", 0.5, 0.6))
    for slot in range(SLOTS):
        for s in (10, 55):
            image = run.image(slot, s).astype(int)
            for name in run.names[slot]:
                k = _index(run, slot, name)
                x, y = int(round(float(run.x[s, k]))), int(round(float(run.y[s, k])))
                level = simrig.disc_level(run.names[slot].index(name), len(run.names[slot]))
                if run.visible[s, k]:
                    assert level <= image[y, x] <= level + simrig.NOISE_LEVELS, (slot, s, name)
                else:
                    assert image[y, x] < simrig.DISC_FLOOR, (slot, s, name)
    tongue = _index(run, 0, "tongue")
    assert run.visible[:, tongue].tolist() == _sets(run, 0.5, 0.6).tolist()


def test_raising_a_hand_lifts_that_hand_in_the_body_cameras_only():
    run = _draw(simrig.Event("raise_hand", 0.2, 0.4, side="left"))
    up = _sets(run, 0.2, 0.4)
    for slot in BODY:
        hand, other = _index(run, slot, "hand_l"), _index(run, slot, "hand_r")
        rest = run.y[~up, hand]
        assert np.all(run.y[up, hand] < rest.min() - 0.3 * SMALL.slots[slot].camera.height_px)
        assert np.ptp(rest) == 0 and np.ptp(run.y[:, other]) == 0
    for slot in FACE:
        assert np.ptp(run.x[:, _index(run, slot, "nose")]) == 0


def test_an_open_mouth_lowers_the_lower_lip_and_the_chin():
    run = _draw(simrig.Event("mouth_open", 0.3, 0.5))
    is_open = _sets(run, 0.3, 0.5)
    for slot in FACE:
        gap = run.y[:, _index(run, slot, "mouth_low")] - run.y[:, _index(run, slot, "mouth_top")]
        assert gap[is_open].min() > 2 * gap[~is_open].max()
        chin = run.y[:, _index(run, slot, "chin")]
        assert chin[is_open].min() > chin[~is_open].max()


def test_a_blink_hides_the_eyes_and_brings_the_lids_down_onto_them():
    run = _draw(simrig.Event("blink", 0.4, 0.55))
    shut = _sets(run, 0.4, 0.55)
    for slot in FACE:
        eye, lid = _index(run, slot, "eye_l"), _index(run, slot, "lid_l")
        assert run.visible[:, eye].tolist() == (~shut).tolist() and run.visible[:, lid].all()
        assert np.allclose(run.y[shut, lid], run.y[shut, eye]) and np.all(run.y[~shut, lid] < run.y[~shut, eye])


def test_moving_moves_the_body_and_never_the_head_posted_face():
    run = _draw(simrig.Event("move", 0.2, 0.8))
    moving = _sets(run, 0.2, 0.8)
    for slot in BODY:
        speed = np.abs(np.diff(run.x[:, :], axis=0))[:, _index(run, slot, "hip_l")]
        assert speed[moving[1:] & moving[:-1]].min() > 0 and speed[~moving[1:] & ~moving[:-1]].max() == 0
    face_columns = slice(0, len(run.names[0]) + len(run.names[1]))
    assert np.ptp(run.x[:, face_columns], axis=0).max() == 0


def test_a_dim_lamp_darkens_its_cameras_images_and_moves_nothing():
    plain = _draw()
    dim = _draw(simrig.Event("lamp_dim", 0.2, 0.3, slot=1, factor=0.5))
    assert truth.encode(dim.truth()) == truth.encode(plain.truth())
    for slot, s in ((1, 25), (1, 35), (0, 25)):
        ratio = dim.image(slot, s).astype(float).mean() / plain.image(slot, s).astype(float).mean()
        assert ratio == pytest.approx(0.5 if (slot, s) == (1, 25) else 1.0, abs=0.01), (slot, s)
    every = _draw(simrig.Event("lamp_dim", 0.2, 0.3))  # every camera, at the simulation's default
    for slot in range(SLOTS):
        ratio = every.image(slot, 25).astype(float).mean() / plain.image(slot, 25).astype(float).mean()
        assert ratio == pytest.approx(simrig.LAMP_DIM_FACTOR, abs=0.01) and simrig.LAMP_DIM_FACTOR < 1, slot


def test_a_camera_off_takes_no_frame_and_the_others_still_do():
    run = _draw(simrig.Event("camera_off", 0.2, 0.3, slot=2))
    gone = _sets(run, 0.2, 0.3)
    assert run.present[gone].tolist() == [0b11011] * 10 and set(run.present[~gone].tolist()) == {0b11111}
    assert run.image(2, 25) is None and run.record(2, 25) is None and run.image(3, 25) is not None
    assert [r.frame for r in run.records(2)] == [t for t in range(100) if not 20 <= t < 30]


def test_the_sounds_and_shaking_are_left_for_the_sound_and_change_no_image():
    plain = _draw()
    run = _draw(simrig.Event("mic_off", 0.0, 1.0, channel="MIC"), simrig.Event("shake", 0.0, 1.0))
    assert all(np.array_equal(run.image(slot, 40), plain.image(slot, 40)) for slot in range(SLOTS))
    assert run.states["mic_off_MIC"].all() and run.states["shake"].all() and run.channels == {}


# The records -----------------------------------------------------------------------------------------------------------


def test_a_record_carries_its_cameras_counts_and_the_barcode():
    run = _draw(seconds=0.2, seed=11)
    camera = SMALL.slots[2].camera
    line = 1 << camera.barcode_line
    for s in (0, 1, 19):
        record = run.record(2, s)
        assert (record.slot, record.frame, record.pulse, record.triggers) == (2, s, s, s)
        assert record.camera_ns == s * 10_000_000 and record.exposure_ns == 2_000_000
        assert (record.width, record.height, record.bits, record.pixel_format) == (192, 120, 8, frames.PixelFormat.MONO8)
        assert record.barcode == run.barcode[s] and record.lines == line * int(run.barcode[s])
        assert record.lines_read == line and record.arrived_ns == 0 and record.gain_mdb == frames.GAIN_UNKNOWN
        assert np.array_equal(record.image(), run.image(2, s))
    assert [r.barcode for r in run.records(0)] == [r.barcode for r in run.records(3)]


def test_the_barcode_is_splitmix64s_lowest_bit():
    """The contract's rule (`docs/contracts/frame-record.md`), against the first numbers of splitmix64 from seed 0 and
    from seed 1234567, as `src/pose_truth.cpp` steps it (state += the constant, then mix), worked out that way by hand
    on 2026-12-19: the rule's closed form is held to the stepping."""
    first = (0xE220A8397B1DCDAF, 0x6E789E6AA1B965F4, 0x06C45D188009454F, 0xF88BB8A8724C81EC)
    assert [simrig.barcode_bit(0, t) for t in range(4)] == [n & 1 for n in first]
    from_1234567 = (6457827717110365317, 3203168211198807973, 9817491932198370423, 4593380528125082431,
                    16408922859458223821)
    assert [simrig.barcode_bit(1234567, t) for t in range(5)] == [n & 1 for n in from_1234567]
    run = _draw(seconds=10.0, seed=2**64 - 1)
    assert run.barcode.tolist() == [simrig.barcode_bit(2**64 - 1, t) for t in range(1000)]
    assert 400 < int(run.barcode.sum()) < 600


def test_a_camera_on_every_second_set_takes_no_frame_between():
    """It is not due in the odd sets, set 0 being the first any camera took. Its frames are numbered by its own triggers,
    so a number left out is still an image lost."""
    half = replace(SMALL, slots=tuple(replace(s, every=2 if s.slot in BODY else 1) for s in SMALL.slots))
    off = [simrig.Event("camera_off", 0.0, 0.03, slot=s) for s in range(SLOTS)]
    run = _draw(*off, simrig.Event("camera_off", 0.13, 0.17, slot=2), seconds=0.3, rig_=half)
    assert run.first_trigger == 3 and run.present[:4].tolist() == [0b11111, 0b10011] * 2
    assert run.status[:, 3].tolist() == [0, 5] * 13 + [0] and not run.status[:, FACE].any()
    # Triggers 13 to 16 are sets 10 to 13: the two due ones have no frame, the others were never to have one.
    assert run.status[8:16, 2].tolist() == [0, 5, 1, 5, 1, 5, 0, 5]
    assert run.image(3, 1) is None and run.record(3, 1) is None and run.image(3, 2) is not None
    records = list(run.records(2))
    assert [r.pulse for r in records] == [t for t in range(3, 30, 2) if t not in (13, 15)]
    assert [r.frame for r in records] == [r.triggers for r in records] == [n for n in range(1, 15) if n not in (6, 7)]
    assert records[1].camera_ns - records[0].camera_ns == 20_000_000
    assert [r.barcode for r in records] == [run.barcode[r.pulse] for r in records]


# No camera's number --------------------------------------------------------------------------------------------------


def test_no_camera_number_in_the_code():
    """The example camera and the small one give the same run but for sizes: where each keypoint is, as a share of the
    image, and everything else."""
    events = (simrig.Event("raise_hand", 0.1, 0.3, side="right"), simrig.Event("move", 0.2, 0.5),
              simrig.Event("blink", 0.1, 0.2), simrig.Event("camera_off", 0.0, 0.1, slot=0))
    small, large = _draw(*events, rig_=SMALL), _draw(*events, rig_=rig.load_rig(EXAMPLE_RIG))
    assert (small.first_trigger, small.sets, small.names) == (large.first_trigger, large.sets, large.names)
    assert np.array_equal(small.present, large.present) and np.array_equal(small.visible, large.visible)
    assert all(np.array_equal(small.states[k], large.states[k]) for k in small.states)
    for slot in range(SLOTS):
        example = large.rig.slots[slot].camera
        columns = [_index(small, slot, name) for name in small.names[slot]]
        for axis, size in (("x", "width_px"), ("y", "height_px")):
            shares = [(getattr(run, axis)[:, columns] + 0.5) / getattr(camera, size)
                      for run, camera in ((small, SMALL.slots[slot].camera), (large, example))]
            assert np.allclose(*shares, atol=1e-6), (slot, axis)
    assert large.image(3, 0).shape == (1200, 1920) and small.image(3, 0).shape == (120, 192)


# What is refused -------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("event", "says"), [
    (dict(kind="wave", start_s=0, end_s=1), "kind wave"),
    (dict(kind="blink", start_s=1, end_s=1), "ends at or before it starts"),
    (dict(kind="blink", start_s=-1, end_s=1), "starts before 0"),
    (dict(kind="blink", start_s=0, end_s=float("inf")), "not a finite"),
    (dict(kind="raise_hand", start_s=0, end_s=1), "side"),
    (dict(kind="raise_hand", start_s=0, end_s=1, side="up"), "side"),
    (dict(kind="camera_off", start_s=0, end_s=1, slot=5), "slot"),
    (dict(kind="mic_off", start_s=0, end_s=1, channel="ACC"), "channel"),
    (dict(kind="lamp_dim", start_s=0, end_s=1, factor=1.5), "factor"),
    (dict(kind="blink", start_s=0, end_s=1, side="left"), "blink takes no side"),
])
def test_a_wrong_event_is_refused_by_name(event, says):
    with pytest.raises(ValueError, match=says):
        simrig.Event(**event)


def test_a_rig_the_simulation_cannot_draw_is_refused(tmp_path):
    camera = (ROOT / "tests" / "fixtures" / "cameras" / "small.toml").read_text()
    (tmp_path / "fast.toml").write_text(camera.replace("rate_hz = 100.0", "rate_hz = 200.0"))
    (tmp_path / "deep.toml").write_text(camera.replace('bits = 8\npixel_format = "mono8"',
                                                       'bits = 12\npixel_format = "mono12p"'))
    for name, says in (("fast", "one trigger"), ("deep", "8-bit")):
        text = SMALL_RIG.read_text().replace('"../cameras/small.toml"', f'"{name}.toml"', 1)
        text = text.replace('"../cameras/small.toml"', f'"{SMALL.slots[1].file}"')
        (tmp_path / f"{name}-rig.toml").write_text(text)
        with pytest.raises(ValueError, match=says):
            simrig.draw(simrig.Script(()), tmp_path / f"{name}-rig.toml", 0.1, 1)
    with pytest.raises(ValueError, match="seed"):
        simrig.draw(simrig.Script(()), SMALL, 0.1, -1)
    with pytest.raises(ValueError, match="trigger"):
        simrig.draw(simrig.Script(()), SMALL, 0.001, 1)
