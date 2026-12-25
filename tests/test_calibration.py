"""One calibration for all cameras (`docs/contracts/calibration.md`), in both readings: Python's
(`wl_xspectator/calibration.py`) and C++'s, asked through `xspectator_calibration_replay`
(tests/cpp/calibration_replay.cpp). The signs are checked against the design's words with points placed by hand and
pixels worked out by hand: a mirrored world gives believable, wrong angles, and two readings can share a mistake."""

from __future__ import annotations

import copy
import itertools
import json
import math
import re
import subprocess
import sys
import tomllib
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

import signals_replay as rp
from wl_xspectator import calibration as cal
from wl_xspectator import message, signalsref
from wl_xspectator.message import SLOTS
from wl_xspectator.rig import ROLES, load_rig

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "tests" / "fixtures" / "calibration" / "example.json"
CONTRACT = ROOT / "docs" / "contracts" / "calibration.md"
REPLAY = rp.BUILD / "xspectator_calibration_replay"
LEFT, RIGHT, BODY_LEFT, BODY_RIGHT, FRONT = range(SLOTS)


def rig_for(document: dict):
    """The rig whose cameras a calibration's file names."""
    small = load_rig(ROOT / "tests" / "fixtures" / "rig" / "small.toml")
    return replace(small, slots=tuple(
        replace(slot, role=c["role"], serial=c["serial"],
                camera=replace(slot.camera, width_px=c["width_px"], height_px=c["height_px"]))
        for slot, c in zip(small.slots, document["cameras"])))


EXAMPLE_FILE = json.loads(EXAMPLE.read_text())
RIG = rig_for(EXAMPLE_FILE)


def example() -> cal.Calibration:
    return cal.Calibration.load(EXAMPLE, RIG)


def ask_cpp(folder: Path, file: Path, rig=RIG, **questions) -> dict | str:
    """C++'s answers, or the key it refused by."""
    assert REPLAY.exists(), f"{REPLAY} is not built: build the C++ first (CHECKPOINT.md)"
    asked = {"file": str(file), "project": [], "ray": [], "triangulate": [], "meet_screen": [], **questions,
             "rig": [{"role": s.role, "serial": s.serial, "width_px": s.camera.width_px, "height_px": s.camera.height_px}
                     for s in rig.slots]}
    (folder / "asked.json").write_text(json.dumps(asked, allow_nan=False))
    ran = subprocess.run([str(REPLAY), str(folder / "asked.json"), str(folder / "answers.json")], capture_output=True,
                         text=True, timeout=60)
    if ran.returncode == 2:
        return ran.stderr.splitlines()[0]
    assert ran.returncode == 0, ran.stderr
    return json.loads((folder / "answers.json").read_text())


def ask_python(file: Path, rig=RIG) -> cal.Calibration | str:
    try:
        return cal.Calibration.load(file, rig)
    except cal.CalibrationError as e:
        assert str(file) in str(e)
        return e.key


def written(folder: Path, c: cal.Calibration, name="calibration.json") -> Path:
    path = folder / name
    path.write_text(cal.file_text(c))
    return path


def with_front(**changes) -> cal.Calibration:
    """The example, with a plain front camera on the z axis, 600 mm before the eyes and level: f 1000 px, middle at (500,
    400), no lens error. It looks back at the animal, so its right is +x (the animal's left), its down -y, its ahead -z."""
    e = example()
    plain = dict(fx=1000.0, fy=1000.0, cx=500.0, cy=400.0, k1=0.0, k2=0.0, p1=0.0, p2=0.0, k3=0.0,
                 R=((1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, -1.0)), t=(0.0, 0.0, 600.0))
    return replace(e, cameras=e.cameras[:FRONT] + (replace(e.cameras[FRONT], **(plain | changes)),))


def both_project(folder: Path, c: cal.Calibration, asked) -> list:
    """What both readings say of `asked`, [slot, x, y, z] each; they must agree."""
    said = ask_cpp(folder, written(folder, c), project=asked)["project"]
    for q, cpp in zip(asked, said, strict=True):
        assert_alike(c.project(q[0], q[1:]), cpp)
    return said


def assert_alike(python, cpp, off=1e-7):
    assert (python is None) == (cpp is None), (python, cpp)
    if python is not None:
        np.testing.assert_allclose(np.array(python), np.array(cpp), rtol=1e-9, atol=off)


# ---- The signs, by hand ---------------------------------------------------------------------------------------------


def test_a_point_to_the_animals_left_is_seen_there(tmp_path):
    """The design's §4: x to the animal's left, y up, z to the screen. A camera before the animal, on the z axis, sees its
    left on the right of the picture and what is up above the middle (a smaller y). By hand: 1000 * 50 / 600 = 83.333."""
    left, up, near, middle = both_project(tmp_path, with_front(), [
        [FRONT, 50, 0, 0], [FRONT, 0, 50, 0], [FRONT, 50, 0, 100], [FRONT, 0, 0, 0]])
    assert middle == pytest.approx([500, 400])
    assert left == pytest.approx([500 + 1000 * 50 / 600, 400])
    assert up == pytest.approx([500, 400 - 1000 * 50 / 600])
    assert near == pytest.approx([600, 400]), "z is toward the screen, so a point at z = 100 is 500 mm from the camera"


def test_the_examples_cameras_see_the_animal_as_they_stand(tmp_path):
    """The simulated rig: the front camera above the monitor sees the animal's left on its right; the camera on the
    animal's left sees the nose (toward the screen) to its left, the one on the right to its right; all are upright."""
    e = example()
    for camera, side in ((LEFT, 1), (BODY_LEFT, 1), (RIGHT, -1), (BODY_RIGHT, -1)):
        assert e.cameras[camera].center()[0] * side > 100, "a left camera stands at x above 0"
    assert e.cameras[FRONT].center() == pytest.approx([0, 600 * math.sin(math.radians(25)), 600 * math.cos(math.radians(25))])
    for slot in range(SLOTS):
        zero, x, y, z = (np.array(p) for p in both_project(tmp_path, e, [
            [slot, 0, 0, 0], [slot, 40, 0, 0], [slot, 0, 40, 0], [slot, 0, 0, 40]]))
        assert (x - zero)[0] > 0, "all five stand before the animal: its left is on their right"
        assert (y - zero)[1] < 0
        if slot != FRONT:
            assert (z - zero)[0] * (1 if e.cameras[slot].center()[0] > 0 else -1) < 0


def test_where_a_line_meets_the_screen_is_as_the_animal_sees_it(tmp_path):
    """The screen is 570 mm ahead in the example. Toward the animal's right is x below 0 in the rig and above 0 on the
    screen; up is up in both. By hand: 570 * 0.1 = 57."""
    c = example()
    lines = [[[0, 0, 0], [0, 0, 1]], [[0, 0, 0], [-0.1, 0, 1]], [[0, 0, 0], [0, 0.1, 1]], [[30, 20, 70], [30, 20, 80]],
             [[0, 0, 0], [-2, 0, 1]], [[0, 0, 0], [0, 0, -1]], [[0, 0, 0], [1, 1, 0]], [[0, 0, 0], [0, 0, 0]]]
    said = ask_cpp(tmp_path, EXAMPLE, meet_screen=lines)["meet_screen"]
    for (start, to), cpp in zip(lines, said, strict=True):
        assert_alike(c.meet_screen(start, to), cpp)
    ahead, right, up, from_left, outside, away, along, nowhere = said
    assert ahead == pytest.approx([0, 0], abs=1e-9)
    assert right == pytest.approx([57, 0], abs=1e-9)
    assert up == pytest.approx([0, 57], abs=1e-9)
    assert from_left == pytest.approx([-30, 20], abs=1e-9)
    assert outside == pytest.approx([1140, 0]), "outside the screen is still a place"
    assert away is along is nowhere is None


def test_the_lens_errors_are_in_their_order(tmp_path):
    """Worked out by hand at x / z = 0.2, y / z = 0.1 (down the picture), so s = 0.05: one lens error at a time."""
    at = [FRONT, 120, -60, 0]
    for errors, x, y in (
            (dict(k1=0.1), 0.2 * 1.005, 0.1 * 1.005),
            (dict(k2=2.0), 0.2 * 1.005, 0.1 * 1.005),
            (dict(k3=40.0), 0.2 * 1.005, 0.1 * 1.005),
            (dict(p1=0.01), 0.2 + 0.0004, 0.1 + 0.0007),
            (dict(p2=0.02), 0.2 + 0.0026, 0.1 + 0.0008)):
        said, = both_project(tmp_path, with_front(**errors), [at])
        assert said == pytest.approx([500 + 1000 * x, 400 + 1000 * y], abs=1e-9), errors


# ---- There and back -------------------------------------------------------------------------------------------------


def _points(seed: int, count: int) -> np.ndarray:
    return np.random.default_rng(seed).uniform((-70, -70, -70), (70, 70, 70), (count, 3))


def _groups():
    return [c for n in range(2, SLOTS + 1) for c in itertools.combinations(range(SLOTS), n)]


def test_a_point_seen_by_any_two_cameras_is_found_again(tmp_path):
    """Within 0.001 mm, from any two cameras and from more, in both readings."""
    c = example()
    asked, truth = [], []
    for point in _points(1, 6):
        for group in _groups():
            asked.append([[slot, *c.project(slot, point), 1.0] for slot in group])
            truth.append(point)
    said = ask_cpp(tmp_path, EXAMPLE, triangulate=asked)["triangulate"]
    for q, point, cpp in zip(asked, truth, said, strict=True):
        python = c.triangulate([cal.Seen(*s) for s in q])
        assert_alike(python, cpp, off=1e-6)
        assert np.abs(cpp[0] - point).max() < 0.001
        assert np.abs(python[0] - point).max() < 0.001


def test_a_ray_runs_from_the_camera_through_what_it_sees(tmp_path):
    c = example()
    points = _points(2, 20)
    asked = [[slot, *c.project(slot, p)] for p in points for slot in range(SLOTS)]
    said = ask_cpp(tmp_path, EXAMPLE, ray=asked)["ray"]
    for q, point, cpp in zip(asked, np.repeat(points, SLOTS, axis=0), said, strict=True):
        assert_alike(c.ray(q[0], q[1:]), cpp)
        start, to = np.array(cpp)
        assert np.linalg.norm(to - start) == pytest.approx(1)
        assert (point - start) @ (to - start) > 0, "it runs ahead of the camera"
        assert np.linalg.norm(np.cross(point - start, to - start)) < 1e-5, "and through the point"


def test_the_claimed_error_holds(tmp_path):
    """With 1 px of noise, at least 95 of 100 places are within twice the claimed error on each axis, for every two
    cameras and for all five. 2000 places each, so that chance moves a share by half a hundredth only. And the error is no idle guess either: the misses are not all far smaller than claimed."""
    c, rng, count = example(), np.random.default_rng(3), 2000
    groups = list(itertools.combinations(range(SLOTS), 2)) + [tuple(range(SLOTS))]
    asked, truth = [], []
    for group in groups:
        for point in rng.uniform(-60, 60, (count, 3)):
            asked.append([[slot, *(np.array(c.project(slot, point)) + rng.normal(0, 1, 2)), 1.0] for slot in group])
            truth.append(point)
    said = ask_cpp(tmp_path, EXAMPLE, triangulate=asked)["triangulate"]
    for q, cpp in list(zip(asked, said, strict=True))[::200]:
        assert_alike(c.triangulate([cal.Seen(*s) for s in q]), cpp, off=1e-6)
    found, error = np.moveaxis(np.array(said), 1, 0)
    missed = ((found - truth) / error).reshape(len(groups), count, 3)
    for group, m in zip(groups, missed):
        assert ((np.abs(m) <= 2).mean(axis=0) >= 0.95).all(), (group, (np.abs(m) <= 2).mean(axis=0))
        assert (np.sqrt((m**2).mean(axis=0)) > 0.6).all(), group


def test_lines_that_miss_each_other_claim_a_larger_error():
    """A point swapped for another in one picture: the lines miss by far more than their sigma, and the error says so."""
    c = example()
    here, there = c.project(LEFT, (0, 0, 0)), c.project(FRONT, (0, 30, 0))
    _, error = c.triangulate([cal.Seen(LEFT, *here, 1.0), cal.Seen(FRONT, *there, 1.0)])
    _, plain = c.triangulate([cal.Seen(LEFT, *here, 1.0), cal.Seen(FRONT, *c.project(FRONT, (0, 0, 0)), 1.0)])
    assert (error > 20 * plain).all()


def test_the_better_camera_counts_for_more():
    c = example()
    seen = [cal.Seen(slot, *c.project(slot, (0, 0, 0)), 1.0) for slot in (LEFT, RIGHT, FRONT)]
    moved = seen[2]._replace(y=seen[2].y + 20)
    trusted = c.triangulate([*seen[:2], moved._replace(sigma_px=0.1)])[0]
    doubted = c.triangulate([*seen[:2], moved._replace(sigma_px=10.0)])[0]
    assert abs(doubted[1]) < 0.1 < 1 < abs(trusted[1])


# ---- Never a number where there is none -----------------------------------------------------------------------------


def test_there_is_no_answer_rather_than_a_wrong_one(tmp_path):
    """Behind a camera, nearly parallel lines, too few cameras, a camera twice, a sigma or pixel that is no number."""
    e = with_front()
    # The body cameras side by side: one moved 10 mm to the side of the front camera, looking the same way.
    beside = replace(e.cameras[FRONT], role="body_left", t=(-10.0, 0.0, 600.0))
    facing = replace(e.cameras[FRONT], role="body_right", R=((-1.0, 0, 0), (0, -1.0, 0), (0, 0, 1.0)), t=(0.0, 0.0, 600.0))
    c = replace(e, cameras=(e.cameras[0], e.cameras[1], beside, facing, e.cameras[4]))
    file = written(tmp_path, c)

    behind = [[FRONT, 0, 0, 600], [FRONT, 0, 0, 700], [FRONT, 10, 10, 601], [LEFT, 700, 0, 400], [SLOTS, 0, 0, 0],
              [FRONT, None, 0, 0]]
    front, left = [FRONT, 500.0, 400.0, 1.0], [LEFT, *c.project(LEFT, (0, 0, 0)), 1.0]
    none = [
        [], [front], [front, front], [front, [BODY_LEFT, 500.0 - 1000 * 10 / 600, 400.0, 1.0]],  # 1 degree apart
        [front, [BODY_RIGHT, 500.0, 400.0, 1.0]],  # face to face: parallel too
        [front, left[:3] + [0.0]], [front, left[:3] + [None]], [[FRONT, None, 400.0, 1.0], left],
        [front, [SLOTS, 1.0, 1.0, 1.0]],
        # The two lines come nearest behind the front camera: the left one's own, turned away.
        [[FRONT, 5500.0, 400.0, 1.0], left],
    ]
    cpp = ask_cpp(tmp_path, file, project=behind, triangulate=none, ray=[[FRONT, None, 0], [SLOTS, 0, 0]],
                  rig=rig_for(json.loads(file.read_text())))
    for q, said in zip(behind, cpp["project"], strict=True):
        assert said is None and c.project(q[0], [math.nan if v is None else v for v in q[1:]]) is None, q
    for q, said in zip(none, cpp["triangulate"], strict=True):
        python = c.triangulate([cal.Seen(s[0], *(math.nan if v is None else v for v in s[1:])) for s in q])
        assert said is None and python is None, q
    assert cpp["ray"] == [None, None]
    assert c.ray(FRONT, (math.nan, 0)) is None and c.ray(SLOTS, (0, 0)) is None


def test_a_lens_error_that_cannot_be_undone_gives_no_line(tmp_path):
    """With k1 = -0.5 the picture ends at 2 / 3 * sqrt(2 / 3) = 0.544 from its middle: past that no line is seen, and
    a point farther to the side than sqrt(2 / 3) = 0.816 would be seen where a nearer one is."""
    c = with_front(k1=-0.5)
    file = written(tmp_path, c)
    rays = [[FRONT, 500 + 1000 * d, 400] for d in (0.1, 0.54, 0.55, 2.0, 50.0)]
    points = [[FRONT, 600 * d, 0, 0] for d in (0.1, 0.81, 0.82, 1.2, 1.4, 5.0)]
    said = ask_cpp(tmp_path, file, ray=rays, project=points)
    assert [r is not None for r in said["ray"]] == [True, True, False, False, False]
    assert [p is not None for p in said["project"]] == [True, True, False, False, False, False]
    for q, cpp in zip(rays, said["ray"]):
        assert_alike(c.ray(q[0], q[1:]), cpp)
    for q, cpp in zip(points, said["project"]):
        assert_alike(c.project(q[0], q[1:]), cpp)


def test_the_lens_models_turn_is_found_alike(tmp_path):
    """Lenses whose model turns back once, twice or never: both readings agree on what is seen, for places far out."""
    for lens in (dict(k1=-0.3, k2=0.2), dict(k1=-0.4, k2=0.02), dict(k1=0.2, k2=-0.1), dict(k3=-0.05), dict(k1=0.3),
                 dict(k1=-0.5, k2=0.2, k3=-0.01), dict(k1=-0.3, k2=0.05, k3=0.001), dict(k1=0.1, k2=-0.2, k3=0.3)):
        c = with_front(**lens)
        both_project(tmp_path, c, [[FRONT, 600 * d, -200 * d, 0] for d in np.linspace(0.05, 4, 60).tolist()])


# ---- The file -------------------------------------------------------------------------------------------------------


def _changed(change) -> dict:
    document = copy.deepcopy(EXAMPLE_FILE)
    change(document)
    return document


def _camera(slot: int, **values):
    return lambda d: d["cameras"][slot].update(values)


OTHER_RIGS = {
    "serial": ("cameras[2].serial", dict(serial="B-2")),
    "role": ("cameras[2].role", dict(role="face_front")),
    "width": ("cameras[2].width_px", dict(width_px=1936)),
    "height": ("cameras[2].height_px", dict(height_px=1216)),
}


@pytest.mark.parametrize("what", OTHER_RIGS)
def test_a_calibration_of_another_rig_is_refused(tmp_path, what):
    """Another serial, role or picture size, by name; a serial in the rig alone too, and in the file alone."""
    key, values = OTHER_RIGS[what]
    other = rig_for(_changed(_camera(2, **values)))
    assert ask_python(EXAMPLE, other) == ask_cpp(tmp_path, EXAMPLE, other) == key
    if what == "serial":
        e = example()
        named = replace(e, cameras=(*e.cameras[:2], replace(e.cameras[2], serial="B-2"), *e.cameras[3:]))
        file = written(tmp_path, named)
        assert ask_python(file) == ask_cpp(tmp_path, file) == key
        assert ask_python(file, other).id == ask_cpp(tmp_path, file, other)["id"] == named.id != e.id


def _mirror(d):
    d["cameras"][4]["R"][0] = [-v for v in d["cameras"][4]["R"][0]]


BROKEN = {
    "version": ("version", lambda d: d.update(version=2)),
    "no version": ("version", lambda d: d.pop("version")),
    "a true version": ("version", lambda d: d.update(version=True)),
    "id": ("id", lambda d: d.update(id="0" * 16)),
    "id a number": ("id", lambda d: d.update(id=5)),
    "a changed number": ("id", _camera(0, cx=766.5)),
    "a changed day": ("id", lambda d: d.update(made="2026-12-23")),
    "a changed screen": ("id", lambda d: [c.__setitem__(2, 571.0) for c in d["screen"]]),
    "made": ("made", lambda d: d.update(made="2026-02-30")),
    "unknown": ("note", lambda d: d.update(note="x")),
    "unknown in a camera": ("cameras[1].k4", _camera(1, k4=0.0)),
    "missing in a camera": ("cameras[3].p2", lambda d: d["cameras"][3].pop("p2")),
    "four cameras": ("cameras", lambda d: d["cameras"].pop()),
    "slots out of order": ("cameras[0].slot", lambda d: d["cameras"].reverse()),
    "a role twice": ("cameras[1].role", _camera(1, role="face_left")),
    "no such role": ("cameras[1].role", _camera(1, role="face_up")),
    "serial": ("cameras[0].serial", _camera(0, serial="a\nb")),
    "a long serial": ("cameras[0].serial", _camera(0, serial="é" * 33)),
    "width": ("cameras[0].width_px", _camera(0, width_px=1520.0)),
    "height": ("cameras[0].height_px", _camera(0, height_px=0)),
    "fx": ("cameras[0].fx", _camera(0, fx=0)),
    "fy": ("cameras[0].fy", _camera(0, fy=-3480.0)),
    "k1": ("cameras[0].k1", _camera(0, k1="0")),
    "a true k1": ("cameras[0].k1", _camera(0, k1=True)),
    "t": ("cameras[0].t", _camera(0, t=[0, 0])),
    "rms": ("cameras[0].rms_px", _camera(0, rms_px=-0.1)),
    "a mirrored camera": ("cameras[4].R", _mirror),
    "a stretched camera": ("cameras[4].R", _camera(4, R=[[1.001, 0, 0], [0, -1, 0], [0, 0, -1]])),
    "a flat R": ("cameras[4].R", _camera(4, R=[1, 0, 0])),
    "a mirrored screen": ("screen", lambda d: d.update(screen=[d["screen"][k] for k in (1, 0, 3, 2)])),
    "a screen upside down": ("screen", lambda d: d.update(screen=[d["screen"][k] for k in (2, 3, 0, 1)])),
    "a screen behind": ("screen", lambda d: [c.__setitem__(2, -570.0) for c in d["screen"]]),
    "a crooked screen": ("screen", lambda d: d["screen"][0].__setitem__(0, 330.0)),
    "a line for a screen": ("screen", lambda d: [c.__setitem__(1, 0.0) for c in d["screen"]]),
    "three corners": ("screen", lambda d: d["screen"].pop()),
    "no place error": ("place_error_mm", lambda d: d.pop("place_error_mm")),
    "a place error of 0": ("place_error_mm", lambda d: d.update(place_error_mm=[0.5, 0.0, 0.5])),
    "two place errors": ("place_error_mm", lambda d: d.update(place_error_mm=[0.5, 0.5])),
    "a changed place error": ("id", lambda d: d.update(place_error_mm=[0.5, 0.5, 0.5])),
    "no direction error": ("direction_error_deg", lambda d: d.pop("direction_error_deg")),
    "a direction error below 0": ("direction_error_deg", lambda d: d.update(direction_error_deg=[0.2, 0.2, -0.2])),
    "text for a direction error": ("direction_error_deg", lambda d: d.update(direction_error_deg=[0.2, "0.2", 0.2])),
    "a changed direction error": ("id", lambda d: d.update(direction_error_deg=[0.2, 0.2, 0.2])),
}


@pytest.mark.parametrize("what", BROKEN)
def test_a_broken_file_is_refused_by_its_key(tmp_path, what):
    key, change = BROKEN[what]
    file = tmp_path / "broken.json"
    file.write_text(json.dumps(_changed(change)))
    assert ask_python(file) == key
    assert ask_cpp(tmp_path, file) == key


def test_a_mirrored_camera_is_called_mirrored(tmp_path):
    """det R is +1 or the file is refused, and the words say why."""
    file = tmp_path / "mirrored.json"
    file.write_text(json.dumps(_changed(_mirror)))
    with pytest.raises(cal.CalibrationError, match="mirrored"):
        cal.Calibration.load(file, RIG)


@pytest.mark.parametrize("text", ["", "[]", "{", "\xff", None])
def test_what_is_no_file_is_refused(tmp_path, text):
    file = tmp_path / "none.json"
    if text is not None:
        file.write_bytes(text.encode("latin-1"))
    assert ask_python(file) == ask_cpp(tmp_path, file) == ""


def test_the_id_is_of_the_values_and_not_of_how_they_are_written(tmp_path):
    """400 and 4e2 and 400.0, -0 and 0: one id. It is worked out here once more, from the contract's words alone."""
    import hashlib
    import struct

    def number(v):
        return struct.pack(">d", v if v else 0.0).hex()

    d = EXAMPLE_FILE
    text = f"calibration 1\nmade {d['made']}\n"
    for c in d["cameras"]:
        text += f"camera {c['slot']}\nrole {c['role']}\nserial {c['serial']}\nwidth_px {c['width_px']}\nheight_px {c['height_px']}\n"
        for key in ("fx", "fy", "cx", "cy", "k1", "k2", "p1", "p2", "k3"):
            text += f"{key} {number(c[key])}\n"
        text += f"R {' '.join(number(v) for row in c['R'] for v in row)}\nt {' '.join(number(v) for v in c['t'])}\n"
        text += f"rms_px {number(c['rms_px'])}\n"
    text += f"screen {' '.join(number(v) for corner in d['screen'] for v in corner)}\n"
    for key in ("place_error_mm", "direction_error_deg"):
        text += f"{key} {' '.join(map(number, d[key]))}\n"
    assert d["id"] == hashlib.sha256(text.encode()).hexdigest()[:16] == example().id
    raw = EXAMPLE.read_text()
    for a, b in (("400.0", "4e2"), ("600.0", "600"), ("[0.0, ", "[-0.0, ")):
        assert a in raw
        raw = raw.replace(a, b)
    file = tmp_path / "other.json"
    file.write_text(raw)
    assert ask_python(file).id == ask_cpp(tmp_path, file)["id"] == d["id"]


def test_what_is_written_is_read_again(tmp_path):
    c = with_front(k3=0.123456789012345678)
    c = replace(c, cameras=(replace(c.cameras[0], serial="é 1"), *c.cameras[1:]))
    file = written(tmp_path, c)
    rig = rig_for(json.loads(file.read_text()))
    assert cal.Calibration.load(file, rig) == c
    assert ask_cpp(tmp_path, file, rig)["id"] == c.id


def test_the_example_is_what_its_tool_makes():
    ran = subprocess.run([sys.executable, str(ROOT / "tools" / "make_calibration_fixture.py"), "--check"],
                         capture_output=True, text=True, timeout=60)
    assert ran.returncode == 0, ran.stdout + ran.stderr


def test_the_contract_names_every_key():
    text = CONTRACT.read_text().split("## The file")[1].split("**From a point")[0]
    named = [k for row in re.findall(r"^\| ((?:`\w+`(?:, )?)+) \|", text, re.M) for k in re.findall(r"`(\w+)`", row)]
    assert tuple(named) == cal.KEYS + cal.CAMERA_KEYS
    for role in ROLES:
        assert f"`{role}`" in text


# ---- The pairs' 3D points in the message ----------------------------------------------------------------------------

NAMES = ("eye_l", "nose", "ear_l")
FAR_OFF = 10.0  # ASSUMED, as in tests/fixtures/signals/example.toml


def _table(calibration_id: str, **changes) -> message.Table:
    """Five cameras that name the same three keypoints in different orders, and the two pairs."""
    cameras = tuple(message.CameraEntry(k, ROLES[k], "truth@1", NAMES[k % 3 :] + NAMES[: k % 3]) for k in range(SLOTS))
    pairs = (message.PairEntry("face", (0, 1), ("nose", "eye_l")), message.PairEntry("body", (2, 3), ("ear_l",)))
    table = message.Table(cameras, pairs, (), (), message.HeadEntry("", calibration_id))
    return replace(table, **changes)


PLACES = {"eye_l": (15.0, 2.0, -3.0), "nose": (1.0, -30.0, 25.0), "ear_l": (55.0, 5.0, -60.0)}


def _seen(c: cal.Calibration, table: message.Table) -> list:
    return [[[*c.project(k, PLACES[name]), 0.9] for name in camera.keypoints] for k, camera in enumerate(table.cameras)]


def _record(table, keypoints, status, points) -> message.Record:
    present = sum(1 << k for k, s in enumerate(status) if s == 0)
    nothing = (math.nan, math.nan, 0.0)
    kept = tuple(tuple(tuple(p) if status[k] == 0 else nothing for p in camera) for k, camera in enumerate(keypoints))
    return message.Record(1, 0, 0, 0, message.UNKNOWN_ERROR, 0, 0, present, tuple(status), kept, points, (), ())


def test_the_pairs_points_in_the_message_come_from_the_calibration(tmp_path):
    """Through a packed message: each pair's points are where they were placed, whatever the order of the names; one seen
    too poorly by one camera, or by a camera not measured, is NaN; without a calibration, all are."""
    c = example()
    table = _table(c.id)
    (tmp_path / "table.bin").write_bytes(rp.table_message(table))
    good = _seen(c, table)
    poor = copy.deepcopy(good)
    poor[1][table.cameras[1].keypoints.index("nose")][2] = 0.49
    edge = copy.deepcopy(good)
    edge[1][table.cameras[1].keypoints.index("nose")][2] = 0.5
    cases = [(good, (0,) * 5), (poor, (0,) * 5), (edge, (0,) * 5), (good, (0, 0, 0, 5, 0))]
    want = [[True, True, True], [False, True, True], [True, True, True], [True, True, False]]
    names = ("nose", "eye_l", "ear_l")
    for calibrated in (True, False):
        asked = {"table": str(tmp_path / "table.bin"), "calibrated": calibrated, "floor": 0.5 if calibrated else None,
                 "far_off": FAR_OFF if calibrated else None,
                 "records": [{"status": s, "keypoints": k} for k, s in cases]}
        cpp = ask_cpp(tmp_path, EXAMPLE, pairs=asked)["pairs"]
        points = cal.PairPoints(c if calibrated else None, table, *((0.5, FAR_OFF) if calibrated else (None, None)))
        for (keypoints, status), given, said in zip(cases, want, cpp, strict=True):
            made = points.step(keypoints, status)
            header = message.Header(message.Kind.PULSES, 1, message.table_id(table), 0)
            sent = message.pack_pulses(header, table, [_record(table, keypoints, status, made)])
            read = message.unpack(sent, {message.table_id(table): table}).records[0].points3d
            assert [len(p) for p in read] == [2, 1]
            flat, flat_cpp = [p for pair in read for p in pair], [p for pair in said for p in pair]
            for name, there, python, other in zip(names, given, flat, flat_cpp, strict=True):
                if there and calibrated:
                    assert python == pytest.approx(PLACES[name], abs=0.001)
                    assert other == pytest.approx(PLACES[name], abs=0.001)
                else:
                    assert all(math.isnan(v) for v in python) and other is None


def test_the_pairs_points_refuse_what_they_cannot_use(tmp_path):
    """No floor, no far_off, a point one camera does not name, and a table that names another calibration, by name."""
    c = example()
    lacking = _table(c.id).cameras
    lacking = (lacking[0], replace(lacking[1], keypoints=("eye_l", "ear_l")), *lacking[2:])
    for key, table, floor, far_off in (
            ("pairs.floor", _table(c.id), None, FAR_OFF), ("pairs.floor", _table(c.id), 1.5, FAR_OFF),
            ("pairs.far_off", _table(c.id), 0.5, None), ("pairs.far_off", _table(c.id), 0.5, 0.0),
            ("pairs.face", _table(c.id, cameras=lacking), 0.5, FAR_OFF),
            ("head.calibration", _table("another"), 0.5, FAR_OFF), ("head.calibration", _table(""), 0.5, FAR_OFF)):
        with pytest.raises(cal.CalibrationError) as refused:
            cal.PairPoints(c, table, floor, far_off)
        assert refused.value.key == key
        (tmp_path / "table.bin").write_bytes(rp.table_message(table))
        asked = {"table": str(tmp_path / "table.bin"), "calibrated": True, "floor": floor, "far_off": far_off,
                 "records": []}
        assert ask_cpp(tmp_path, EXAMPLE, pairs=asked) == key
    no_points = tuple(replace(p, points=()) for p in _table(c.id).pairs)
    assert cal.PairPoints(c, _table(c.id, pairs=no_points), None, None).step([()] * 5, (0,) * 5) == ((), ())


def _swapped(roll: float) -> tuple:
    """A pair of eyes 30 mm apart and level but for `roll` degrees, all else as `_seen`, and the two swapped in the right
    camera. Gives the table, the keypoints before and after the swap, and the two places."""
    c = example()
    names = ("eye_l", "eye_r")
    cameras = tuple(message.CameraEntry(k, ROLES[k], "truth@1", names) for k in range(SLOTS))
    table = message.Table(cameras, (message.PairEntry("face", (0, 1), names),), (), (), message.HeadEntry("", c.id))
    left = 15 * np.array([math.cos(math.radians(roll)), math.sin(math.radians(roll)), 0])
    right_way = [[[*c.project(k, p), 0.9] for p in (left, -left)] for k in range(SLOTS)]
    swapped = copy.deepcopy(right_way)
    swapped[RIGHT].reverse()
    return table, right_way, swapped, left


def _both_pairs(folder, table, records, far_off) -> list:
    """The first pair's points of each record, in both readings, which must agree; None where not given."""
    (folder / "table.bin").write_bytes(rp.table_message(table))
    asked = {"table": str(folder / "table.bin"), "calibrated": True, "floor": 0.5, "far_off": far_off,
             "records": [{"status": (0,) * 5, "keypoints": k} for k in records]}
    points = cal.PairPoints(example(), table, 0.5, far_off)
    out = []
    for keypoints, (cpp, *_) in zip(records, ask_cpp(folder, EXAMPLE, pairs=asked)["pairs"], strict=True):
        python = [None if math.isnan(p[0]) else p for p in points.step(keypoints, (0,) * 5)[0]]
        for a, b in zip(python, cpp, strict=True):
            assert (a is None) == (b is None)
            assert a is None or a == pytest.approx(b, abs=1e-3)
        out.append(cpp)
    return out


def test_a_point_swapped_left_for_right_in_one_camera_is_not_given(tmp_path):
    """The head tilted by 10 degrees: the lines of a swapped point pass each other by tens of px, and it is NaN. The same
    points the right way round are given, and so are the swapped ones under a `far_off` above their miss."""
    table, right_way, swapped, left = _swapped(10)
    given, refused = _both_pairs(tmp_path, table, [right_way, swapped], FAR_OFF)
    assert given[0] == pytest.approx(left, abs=0.001) and given[1] == pytest.approx(-left, abs=0.001)
    assert refused == [None, None]
    assert None not in _both_pairs(tmp_path, table, [swapped], 1000.0)[0]


def test_a_swap_along_the_same_line_cannot_be_seen(tmp_path):
    """**The case `far_off` does not catch.** Both side cameras stand at eye height, so with a level head the two eyes lie
    in one plane with both cameras: the lines of the swapped points meet exactly, at a wrong place. By hand: the left
    camera's line to one eye and the right one's to the other cross on the middle plane, off by 15 mm sideways."""
    table, _, swapped, left = _swapped(0)
    (first, second), = _both_pairs(tmp_path, table, [swapped], FAR_OFF)
    assert first == pytest.approx([0, 0, first[2]], abs=0.01) and second == pytest.approx([0, 0, second[2]], abs=0.01)
    assert abs(first[2]) > 5 and first[2] * second[2] < 0, "before and behind the eyes: given, and wrong"


def test_the_pairs_settings_are_the_signal_files(tmp_path):
    """`[pairs]` of the signal file: `floor`, a number from 0 to 1, and `far_off`, above 0; a file without it has none."""
    table = _table("")
    sound = rp.toml_text(rp.SOUND, {})

    def load(text):
        file = tmp_path / "signals.toml"
        file.write_text(sound + text)
        try:
            found = signalsref.load(file, table)
            return found.pairs_floor, found.pairs_far_off
        except signalsref.SignalsError as e:
            return e.key

    assert load("") == (None, None)
    assert load("\n[pairs]\nfloor = 0.6\nfar_off = 8\n") == (0.6, 8.0)
    for floor in ("", "floor = 1.1", "floor = true"):
        assert load(f"\n[pairs]\nfar_off = 8.0\n{floor}\n") == "pairs.floor"
    for far_off in ("", "far_off = 0", "far_off = -1.0", "far_off = inf", "far_off = '8'"):
        assert load(f"\n[pairs]\nfloor = 0.6\n{far_off}\n") == "pairs.far_off"
    assert load("\n[pairs]\nfloor = 0.6\nfar_off = 8.0\nroof = 1\n") == "pairs.roof"
    fixture = tomllib.loads((ROOT / "tests" / "fixtures" / "signals" / "example.toml").read_text())["pairs"]
    assert fixture == {"floor": 0.5, "far_off": FAR_OFF}
