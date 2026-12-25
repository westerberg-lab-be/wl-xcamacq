"""An animal's head shape (`docs/contracts/head-shape.md`): the file, in Python's reading (`wl_xspectator/headshape.py`) and
C++'s (asked through `xspectator_calibration_replay`), and the two ways one is made. The head is invented."""

from __future__ import annotations

import copy
import json
import math
import re
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

import make_head_fixture as fixture
import test_calibration as tc
from wl_xspectator import headshape as hs
from wl_xspectator import simhead

ROOT = Path(__file__).resolve().parent.parent
HEAD = ROOT / "tests" / "fixtures" / "head"
CONTRACT = ROOT / "docs" / "contracts" / "head-shape.md"
SHAPE_FILE = json.loads((HEAD / "shape.json").read_text())


def shape() -> hs.Shape:
    return hs.Shape.load(HEAD / "shape.json")


def marks() -> hs.Marks:
    return hs.Marks.load(HEAD / "marks.json")


def refused(make, *args, **named) -> hs.HeadShapeError:
    with pytest.raises(hs.HeadShapeError) as e:
        make(*args, **named)
    return e.value


# ---- The file -------------------------------------------------------------------------------------------------------


def test_the_fixture_is_what_its_tool_makes():
    ran = subprocess.run([sys.executable, str(ROOT / "tools" / "make_head_fixture.py"), "--check"], capture_output=True,
                         text=True, timeout=60)
    assert ran.returncode == 0, ran.stdout + ran.stderr


def _point(i, **values):
    return lambda d: d["points"][i].update(values)


def _flatten(d):
    """Every point within 1.9 mm of a slanted plane."""
    for i, p in enumerate(d["points"]):
        x, y, _ = p["mm"]
        p["mm"] = [x, y, 0.5 * x - 0.3 * y + (1.9 if i % 2 else 0.0)]


def _in_a_line(d):
    for i, p in enumerate(d["points"]):
        p["mm"] = [float(i), 2.0 * i, 0.0]


BROKEN = {
    "nothing wrong": (None, lambda d: None),
    "a later version": (None, lambda d: d.update(version=7)),
    "video": (None, lambda d: d.update(made_from="video", provisional=True)),
    "four points": (None, lambda d: d.update(points=[d["points"][i] for i in (0, 5, 8, 9)])),
    "a mouth in the middle of a name": (None, _point(4, name="above_mouth")),
    "not accepted": ("accepted_by_person", lambda d: d.update(accepted_by_person=False)),
    "accepted by a number": ("accepted_by_person", lambda d: d.update(accepted_by_person=1)),
    "version 0": ("version", lambda d: d.update(version=0)),
    "a true version": ("version", lambda d: d.update(version=True)),
    "version 1.0": ("version", lambda d: d.update(version=1.0)),
    "no version": ("version", lambda d: d.pop("version")),
    "no name": ("name", lambda d: d.update(name="")),
    "a long name": ("name", lambda d: d.update(name="é" * 31 + "x")),
    "made from thin air": ("made_from", lambda d: d.update(made_from="mri")),
    "a video not provisional": ("provisional", lambda d: d.update(made_from="video")),
    "a scan provisional": ("provisional", lambda d: d.update(provisional=True)),
    "unknown": ("note", lambda d: d.update(note="x")),
    "unknown in a point": ("points[2].outward", _point(2, outward=[0, 0, 1])),
    "missing in a point": ("points[2].error_mm", lambda d: d["points"][2].pop("error_mm")),
    "three points": ("points", lambda d: d.update(points=d["points"][-3:])),
    "points not a list": ("points", lambda d: d.update(points={})),
    "too many points": ("points", lambda d: d.update(points=[d["points"][0] | {"name": f"p{i}"} for i in range(37)])),
    "mouth_l": ("points[3].name", _point(3, name="mouth_l")),
    "mouth_top": ("points[3].name", _point(3, name="mouth_top")),
    "chin": ("points[3].name", _point(3, name="chin")),
    "tongue": ("points[3].name", _point(3, name="tongue")),
    "lid_r": ("points[3].name", _point(3, name="lid_r")),
    "a name twice": ("points[3].name", _point(3, name="eye_in_l")),
    "a long point's name": ("points[0].name", _point(0, name="a" * 17)),
    "a name with a newline": ("points[0].name", _point(0, name="a\nb")),
    "two numbers": ("points[1].mm", _point(1, mm=[1.0, 2.0])),
    "text for mm": ("points[1].mm", _point(1, mm=[1.0, 2.0, "3"])),
    "no error": ("points[1].error_mm", _point(1, error_mm=0)),
    "text for an error": ("points[1].error_mm", _point(1, error_mm="1")),
    "flat": ("points", _flatten),
    "on a line": ("points", _in_a_line),
    "all in one place": ("points", lambda d: [p.update(mm=[1.0, 2.0, 3.0]) for p in d["points"]]),
}


def test_both_readings_take_and_refuse_the_same_files(tmp_path):
    files, want = [], []
    for i, (key, change) in enumerate(BROKEN.values()):
        document = copy.deepcopy(SHAPE_FILE)
        change(document)
        files.append(tmp_path / f"{i}.json")
        files[-1].write_text(json.dumps(document))
        want.append(key)
    for i, text in enumerate(("", "[]", "{", None)):
        files.append(tmp_path / f"none{i}.json")
        if text is not None:
            files[-1].write_text(text)
        want.append("")
    said = tc.ask_cpp(tmp_path, tc.EXAMPLE, shapes=[str(f) for f in files])["shapes"]
    for what, file, key, cpp in zip([*BROKEN, "empty", "a list", "cut", "no file"], files, want, said, strict=True):
        if key is not None:
            e = refused(hs.Shape.load, file)
            assert (e.key, cpp) == (key, {"refused": key}), what
            assert str(file) in str(e)
            continue
        read = hs.Shape.load(file)
        assert (cpp["label"], cpp["provisional"]) == (read.label, read.provisional), what
        assert [(p["name"], tuple(p["mm"]), p["error_mm"]) for p in cpp["points"]] == [
            (p.name, p.mm, p.error_mm) for p in read.points]


def test_what_is_written_is_read_again(tmp_path):
    odd = replace(shape(), name='é "1"', points=tuple(replace(p, error_mm=0.1 + 0.2) for p in shape().points))
    (tmp_path / "shape.json").write_text(hs.file_text(odd))
    assert hs.Shape.load(tmp_path / "shape.json") == odd


def test_only_the_step_of_its_own_accepts_a_shape(tmp_path):
    """What is made is not accepted, and is refused for use, until a person takes that step."""
    made = hs.from_marks(marks())
    assert made.accepted_by_person is False
    file = tmp_path / "shape.json"
    file.write_text(hs.file_text(made))
    assert refused(hs.Shape.load, file).key == "accepted_by_person"
    assert hs.Shape.read(file) == made
    assert hs.accept(file) == hs.Shape.load(file) == replace(made, accepted_by_person=True)


def test_the_contract_names_every_key():
    text = CONTRACT.read_text().split("## The file")[1].split("**A file is refused")[0]
    named = [k for row in re.findall(r"^\| ((?:`\w+`(?:, )?)+) \|", text, re.M) for k in re.findall(r"`(\w+)`", row)]
    assert tuple(named) == hs.KEYS + hs.POINT_KEYS
    text = CONTRACT.read_text().split("## From a scan")[1].split("## From video")[0]
    assert all(f"`{key}`" in text for key in (*hs.MARKS_KEYS, *hs.ZERO))


# ---- From a scan ----------------------------------------------------------------------------------------------------


def moved(m: hs.Marks, change) -> hs.Marks:
    """The same marks, every place put through `change`."""
    def at(place):
        return tuple(float(v) for v in change(np.array(place)))

    return replace(m, points=tuple(replace(p, mm=at(p.mm)) for p in m.points),
                   zero={k: at(v) for k, v in m.zero.items()})


def renamed(m: hs.Marks, names=(), zero=()) -> hs.Marks:
    """Left and right swapped in the names given, without their `_l` and `_r`."""
    swap = {f"{n}_{a}": f"{n}_{b}" for n in (*names, *zero) for a, b in ("lr", "rl")}
    return replace(m, points=tuple(replace(p, name=swap.get(p.name, p.name)) for p in m.points),
                   zero={swap.get(k, k): v for k, v in m.zero.items()})


SIDES = ("eye_in", "eye_out", "brow", "ear")


def test_a_scan_turned_and_moved_at_will_gives_the_same_shape():
    """And the shape is the one the marks were made from: x to the animal's left, y up, z out of the face."""
    rng = np.random.default_rng(1)
    for _ in range(50):
        turn, shift = hs.rotation(*rng.uniform(-180, 180, 3)), rng.uniform(-500, 500, 3)
        made = hs.from_marks(moved(marks(), lambda p: turn @ p + shift))
        assert made.names == tuple(fixture.POINTS)
        for p in made.points:
            assert p.mm == pytest.approx(fixture.POINTS[p.name][0], abs=1e-5)
            assert p.error_mm == fixture.POINTS[p.name][1]
        assert (made.made_from, made.provisional, made.label) == ("scan", False, "invented@1")


def test_the_zero_is_the_skulls_plane():
    """The orbits' lower edges raised by 10 mm on the skull: the plane through them and the ear canals then rises toward the
    face, by hand atan(10 / 57) = 9.95 degrees, so the same head's points come out nodded down by that."""
    lying = moved(marks(), lambda p: hs.rotation(*fixture.SCAN_ANGLES).T @ (p - fixture.SCAN_PLACE))
    raised = replace(lying, zero={k: (x, y + 10 * k.startswith("orbit"), z) for k, (x, y, z) in lying.zero.items()})
    by = math.degrees(math.atan2(10, 57))
    made = {p.name: p.mm for p in hs.from_marks(raised).points}
    for name, (place, *_) in fixture.POINTS.items():
        assert made[name] == pytest.approx(tuple(hs.rotation(0, -by, 0) @ np.array(place)), abs=1e-5)


def mirrored(m):
    return moved(m, lambda p: p * [-1, 1, 1])


SWAPPED = {
    "a mirrored scan": ("points", mirrored),
    "every left and right": ("points", lambda m: renamed(m, SIDES, ("orbit", "ear_canal"))),
    "every point's, not the zero's": ("eye_in_l", lambda m: renamed(m, SIDES)),
    "the zero's, not the points'": ("eye_in_l", lambda m: renamed(m, (), ("orbit", "ear_canal"))),
    "the orbits": ("zero.orbit_l", lambda m: renamed(m, (), ("orbit",))),
    "the ear canals": ("eye_in_l", lambda m: renamed(m, (), ("ear_canal",))),
    "the ears": ("ear_l", lambda m: renamed(m, ("ear",))),
    "one corner of the eyes": ("eye_in_l", lambda m: renamed(m, ("eye_in",))),
    "orbits for ear canals": ("points", lambda m: replace(m, zero={
        k.replace("orbit", "x").replace("ear_canal", "orbit").replace("x", "ear_canal"): v for k, v in m.zero.items()})),
}


@pytest.mark.parametrize("what", SWAPPED)
def test_a_mirrored_scan_and_swapped_sides_are_refused(what):
    key, change = SWAPPED[what]
    e = refused(hs.from_marks, change(marks()))
    assert e.key == key, e
    assert "swapped" in str(e)


def test_a_mirrored_scan_with_its_sides_swapped_cannot_be_seen():
    """**What the marks alone cannot show:** a mirrored scan whose left and right were named as they look is a head that could
    be. It is taken, as the mirrored head (the contract says so)."""
    made = hs.from_marks(renamed(mirrored(marks()), SIDES, ("orbit", "ear_canal")))
    assert {p.name: p.mm for p in made.points}["ear_l"] == pytest.approx((48, 6, -52), abs=1e-5)


def test_marks_that_fix_no_frame_are_refused(tmp_path):
    m = marks()
    assert refused(hs.from_marks, replace(m, points=tuple(p for p in m.points if p.name not in ("eye_in_r", "eye_out_r")))
                   ).key == "points"
    one_place = replace(m, zero=dict.fromkeys(hs.ZERO, (0.0, 0.0, 0.0)))
    assert refused(hs.from_marks, one_place).key == "points"
    chin = replace(m, points=(*m.points, hs.Point("chin", (0.0, 0.0, 0.0), 1.0)))
    assert refused(hs.from_marks, chin).key == "points[11].name"
    document = json.loads((HEAD / "marks.json").read_text())
    for key, change in (("zero.orbit_l", lambda d: d["zero"].pop("orbit_l")), ("zero", lambda d: d.update(zero=[])),
                        ("points[0].mm", _point(0, mm=None)), ("version", lambda d: d.pop("version"))):
        broken = copy.deepcopy(document)
        change(broken)
        (tmp_path / "marks.json").write_text(json.dumps(broken))
        assert refused(hs.Marks.load, tmp_path / "marks.json").key == key


# ---- From video -----------------------------------------------------------------------------------------------------

E = simhead.Event
MOVES = [E("turn", 0, 1, 50), E("turn", 1, 2, -50), E("turn", 2.2, 3, 30), E("nod", 0.5, 1.5, 25), E("nod", 1.7, 2.7, -25),
         E("lean", 2, 3, 15), E("sink", 0.3, 1.3, 20)]


def filmed(script, seed=1, noise_px=1.0) -> list:
    head = simhead.SimHead.load(HEAD / "shape.json", HEAD / "outward.json")
    return simhead.draw(script, tc.RIG, tc.example(), head, 3.0, seed).spots(noise_px)


def from_video(sets) -> hs.Shape:
    return hs.from_video(sets, tc.example(), name="v", version=2)


def laid_on(made: hs.Shape) -> tuple[np.ndarray, np.ndarray]:
    """What is left of `made`'s points once it is turned and moved, not stretched, onto the true shape; and that turn."""
    true, found = shape(), dict(zip(made.names, made.places()))
    a, b = np.array([found[n] for n in true.names]), true.places()
    u, _, v = np.linalg.svd((b - b.mean(axis=0)).T @ (a - a.mean(axis=0)))
    R = u @ v
    assert np.linalg.det(R) > 0, "a mirrored head"
    return (a - a.mean(axis=0)) @ R.T + b.mean(axis=0) - b, R


@pytest.mark.parametrize("seed", [1, 2])
def test_from_video_finds_the_simulated_shape(seed):
    """300 sets with 1 px of noise: within 1 mm, and its size is the cameras', since nothing is stretched here."""
    sets = filmed(MOVES, seed)
    assert len(sets) == 300
    made = from_video(sets)
    assert (made.made_from, made.provisional, made.accepted_by_person, made.label) == ("video", True, False, "v@2")
    off, _ = laid_on(made)
    assert math.sqrt((off**2).sum(axis=1).mean()) < 1.0
    # The claimed errors are of the size of the true ones: 33 numbers, in units of their error.
    errors = {p.name: p.error_mm for p in made.points}
    ratio = off / np.array([errors[n] for n in shape().names])[:, None]
    assert 0.6 < math.sqrt((ratio**2).mean()) < 1.6


def test_the_zero_of_a_shape_from_video_rests_on_the_eyes_and_ears():
    """Level is the line from the ears to the eyes. On the invented head the ears lie 6 mm above the eyes, 51 mm behind
    them: by hand its zero differs from the skull's by atan(6 / 51) = 6.7 degrees of nod, and by no turn or tilt."""
    made = from_video(filmed(MOVES))
    at = {p.name: np.array(p.mm) for p in made.points}
    eyes = sum(at[n] for n in ("eye_in_l", "eye_out_l", "eye_in_r", "eye_out_r")) / 4
    assert eyes == pytest.approx([0, 0, 0], abs=1e-5)
    assert (at["ear_l"] + at["ear_r"])[1] == pytest.approx(0, abs=1e-5)
    assert at["ear_l"][0] > 40 and at["ear_r"][0] < -40 and at["nose"][2] > 15 and at["crown"][1] > 40
    _, R = laid_on(made)
    assert math.degrees(math.asin(R[2, 1])) == pytest.approx(math.degrees(math.atan2(6, 51)), abs=0.2)
    assert abs(R[0, 1]) < 0.01 and abs(R[0, 2]) < 0.02


def test_sets_of_one_pose_are_refused_and_what_is_missing_is_said():
    e = refused(from_video, filmed([]))
    assert e.key == "sets" and "missing: sets with the head turned" in str(e)
    sinking = refused(from_video, filmed([E("sink", 0, 3, 30)]))  # moved, never turned
    assert "missing: sets with the head turned" in str(sinking)


def test_a_point_two_cameras_never_saw_at_once_is_named():
    script = [*MOVES, E("hide", 0, 3, names=("crown",), slot=0), E("hide", 0, 3, names=("crown",), slot=1)]
    e = refused(from_video, filmed(script))
    assert "crown seen by two cameras at once" in str(e) and "ear" not in str(e)


def test_sets_no_shape_can_come_from_are_refused():
    sets = filmed(MOVES)

    def with_names(change):
        return [[spot._replace(name=change(spot.name)) for spot in spots] for spots in sets]

    def other_side(name):
        return name[:-1] + {"l": "r", "r": "l"}[name[-1]] if name[-2:] in ("_l", "_r") else name

    assert "upside down" in str(refused(from_video, with_names(other_side)))
    assert "moves against the skull" in str(refused(from_video, with_names(lambda n: "chin" if n == "nose" else n)))
    assert "no ear on the left" in str(refused(from_video, with_names(lambda n: n.replace("ear_", "side_"))))
    assert "no set shows" in str(refused(from_video, [[s for s in spots if s.slot == 0] for spots in sets]))
    assert refused(from_video, []).key == "sets"
    first = sets[0][0]
    for bad in (first, first._replace(slot=5), first._replace(slot=1, name="x", sigma_px=0.0),
                first._replace(slot=1, name="x", x=math.nan)):
        assert refused(from_video, [[*sets[0], bad]]).key == "sets[0]"
