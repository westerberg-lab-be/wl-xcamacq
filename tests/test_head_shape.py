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
    "no zero error": ("zero_error_deg", lambda d: d.pop("zero_error_deg")),
    "two zero errors": ("zero_error_deg", lambda d: d.update(zero_error_deg=[1.0, 1.0])),
    "a zero error of 0": ("zero_error_deg", lambda d: d.update(zero_error_deg=[1.0, 0.0, 1.0])),
    "text for a zero error": ("zero_error_deg", lambda d: d.update(zero_error_deg=[1.0, 1.0, "1"])),
    "no error of the zero's place": ("zero_error_mm", lambda d: d.pop("zero_error_mm")),
    "an error of the zero's place of 0": ("zero_error_mm", lambda d: d.update(zero_error_mm=0)),
    "a list for it": ("zero_error_mm", lambda d: d.update(zero_error_mm=[0.2, 0.2, 0.2])),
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
        assert tuple(cpp["zero_error_deg"]) == read.zero_error_deg and cpp["zero_error_mm"] == read.zero_error_mm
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
    assert all(f"`{key}`" in text for key in (*hs.MARKS_KEYS, *hs.ZERO_KEYS, *hs.ZERO))


# ---- From a scan ----------------------------------------------------------------------------------------------------


def moved(m: hs.Marks, change) -> hs.Marks:
    """The same marks, every place put through `change`."""
    def at(place):
        return tuple(float(v) for v in change(np.array(place)))

    return replace(m, points=tuple(replace(p, mm=at(p.mm)) for p in m.points),
                   zero={k: (at(mm), error) for k, (mm, error) in m.zero.items()})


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
    raised = replace(lying, zero={k: ((x, y + 10 * k.startswith("orbit"), z), error)
                                   for k, ((x, y, z), error) in lying.zero.items()})
    by = math.degrees(math.atan2(10, 57))
    made = {p.name: p.mm for p in hs.from_marks(raised).points}
    for name, (place, *_) in fixture.POINTS.items():
        assert made[name] == pytest.approx(tuple(hs.rotation(0, -by, 0) @ np.array(place)), abs=1e-5)


def test_how_well_a_scans_zero_is_known():
    """By trial: marks of the zero moved at random by their stated errors, each place's its own, turn the frame by as much as
    `zero_error_deg` says, in each angle."""
    rng, m = np.random.default_rng(3), marks()
    m = replace(m, zero={k: (mm, error) for (k, (mm, _)), error in zip(m.zero.items(), (0.5, 1.0, 2.0, 1.5))})
    true, angles = hs.from_marks(m), []
    for _ in range(800):
        off = {k: (tuple(np.array(mm) + rng.normal(0, error, 3)), error) for k, (mm, error) in m.zero.items()}
        angles.append(angles_off(hs.from_marks(replace(m, zero=off)), true))
    assert np.std(angles, axis=0) == pytest.approx(np.array(true.zero_error_deg), rel=0.09)


@pytest.mark.parametrize("errors, want", [((0.5, 0.5, 0.5, 0.5), 0.25), ((1.0, 2.0, 0.5, 1.5), math.sqrt(1 + 4 + 0.25 + 2.25) / 4)])
def test_how_well_a_scans_origin_is_known(errors, want):
    """It is midway between the eyes, so each corner of an eye counts a quarter. And by trial: corners marked anew with their errors
    move every other point of the shape by as much."""
    rng, m = np.random.default_rng(4), marks()
    of = dict(zip(("eye_in_l", "eye_out_l", "eye_in_r", "eye_out_r"), errors))
    m = replace(m, points=tuple(replace(p, error_mm=of.get(p.name, p.error_mm)) for p in m.points))
    true, moved = hs.from_marks(m), []
    assert true.zero_error_mm == pytest.approx(want, abs=1e-6)
    for _ in range(800):
        off = tuple(replace(p, mm=tuple(np.array(p.mm) + rng.normal(0, p.error_mm, 3))) if p.name in of else p for p in m.points)
        moved.append(np.subtract(hs.from_marks(replace(m, points=off)).points[5].mm, true.points[5].mm))
    assert np.std(moved, axis=0) == pytest.approx(np.full(3, want), rel=0.09)


@pytest.mark.parametrize("sd, want", [
    ((3, 0, 0), (0, 0, 0)),  # to the side: along the line from right to left, and across the one to the front
    ((0, 0, 1), (2 / 108, 0, 0)),  # out of the face: the head turns
    ((0, 1, 0), (0, 1 / 57, 2 / 108)),  # up: it nods and tilts
])
def test_each_angles_error_is_its_own(sd, want):
    """By hand, for the invented head: 108 mm is the sum of the two lines from right to left, 57 mm from canals to orbits;
    four equal errors add up to twice one."""
    zero = {k: np.array(v) for k, v in fixture.ZERO.items()}
    _, errors = hs._framed(zero, dict.fromkeys(hs.ZERO, np.diag(np.square(sd).astype(float))),
                           dict(zip(shape().names, shape().places())), 0.5)
    assert errors == pytest.approx(np.degrees(want), abs=1e-5)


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


def angles_off(made: hs.Shape, true: hs.Shape) -> tuple[float, float, float]:
    """How far `made`'s zero is turned, nodded and tilted from `true`'s, degrees (R = Ry(turn) Rx(-nod) Rz(tilt))."""
    _, R = laid_on(made, true)
    return tuple(math.degrees(v) for v in (math.atan2(R[0, 2], R[2, 2]), math.asin(R[1, 2]), math.atan2(R[1, 0], R[1, 1])))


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
    one_place = replace(m, zero=dict.fromkeys(hs.ZERO, ((0.0, 0.0, 0.0), 1.0)))
    assert refused(hs.from_marks, one_place).key == "zero"
    chin = replace(m, points=(*m.points, hs.Point("chin", (0.0, 0.0, 0.0), 1.0)))
    assert refused(hs.from_marks, chin).key == "points[11].name"
    document = json.loads((HEAD / "marks.json").read_text())
    for key, change in (("zero.orbit_l", lambda d: d["zero"].pop("orbit_l")), ("zero", lambda d: d.update(zero=[])),
                        ("zero.orbit_r.error_mm", lambda d: d["zero"]["orbit_r"].update(error_mm=0)),
                        ("zero.orbit_r.mm", lambda d: d["zero"]["orbit_r"].update(mm=[0, 0])),
                        ("points[0].mm", _point(0, mm=None)), ("version", lambda d: d.pop("version"))):
        broken = copy.deepcopy(document)
        change(broken)
        (tmp_path / "marks.json").write_text(json.dumps(broken))
        assert refused(hs.Marks.load, tmp_path / "marks.json").key == key


# ---- From video -----------------------------------------------------------------------------------------------------

E = simhead.Event
MOVES = [E("turn", 0, 1, 50), E("turn", 1, 2, -50), E("turn", 2.2, 3, 30), E("nod", 0.5, 1.5, 25), E("nod", 1.7, 2.7, -25),
         E("lean", 2, 3, 15), E("sink", 0.3, 1.3, 20)]


HEAD_SEEN = simhead.SimHead.load(HEAD / "shape.json", HEAD / "outward.json")
LEFT, RIGHT, FRONT = 0, 1, 4
#: Which pictures the person marks: each ear canal in its side camera, in six head directions; each orbit in its side
#: camera and the front one, in three.
CANALS = (0, 30, 60, 110, 150, 250)
ORBITS = (0, 60, 130)
PLAN = [*((s, LEFT, "ear_canal_l") for s in CANALS), *((s, RIGHT, "ear_canal_r") for s in CANALS),
        *((s, slot, "orbit_l") for s in ORBITS for slot in (LEFT, FRONT)),
        *((s, slot, "orbit_r") for s in ORBITS for slot in (RIGHT, FRONT))]


def film(script=MOVES, seed=1, noise_px=1.0, plan=PLAN, mark_px=2.0, every=1) -> tuple[list, list]:
    """Every `every`-th set of 300 as the cameras saw it, and the marks of `plan`, whose sets are counted in the 300. The skin
    lies on the bone here: a mark is the zero's own place, seen through the calibration, with noise."""
    run = simhead.draw(script, tc.RIG, tc.example(), HEAD_SEEN, 3.0, seed)
    rng, c, zero = np.random.default_rng([seed, 7]), tc.example(), []
    for s, slot, place in plan:
        s -= s % every
        x, y = c.project(slot, hs.rotation(*run.head[s, 3:]) @ np.array(fixture.ZERO[place]) + run.head[s, :3])
        assert 0 <= x < c.cameras[slot].width_px and 0 <= y < c.cameras[slot].height_px, "outside the picture"
        zero.append(hs.ZeroSpot(s // every, slot, place, *(np.array([x, y]) + rng.normal(0, mark_px, 2)).tolist(), mark_px))
    return run.spots(noise_px)[::every], zero


def learn(sets, zero) -> hs.Learned:
    return hs.from_video(sets, tc.example(), zero, name="v", version=2)


def laid_on(made: hs.Shape, true: hs.Shape | None = None) -> tuple[np.ndarray, np.ndarray]:
    """What is left of `made`'s points once it is turned and moved, not stretched, onto the true shape; and that turn."""
    true, found = true or shape(), dict(zip(made.names, made.places()))
    a, b = np.array([found[n] for n in true.names]), true.places()
    u, _, v = np.linalg.svd((b - b.mean(axis=0)).T @ (a - a.mean(axis=0)))
    R = u @ v
    assert np.linalg.det(R) > 0, "a mirrored head"
    return (a - a.mean(axis=0)) @ R.T + b.mean(axis=0) - b, R


@pytest.mark.parametrize("seed", [1, 2])
def test_from_video_finds_the_simulated_shape(seed):
    """300 sets with 1 px of noise: within 1 mm, and its size is the cameras', since nothing is stretched here."""
    sets, zero = film(seed=seed)
    assert len(sets) == 300
    made, left_out, used = learn(sets, zero)
    assert (made.made_from, made.provisional, made.accepted_by_person, made.label) == ("video", True, False, "v@2")
    assert set(made.names) == set(shape().names), "the zero's places are no points of the shape"
    assert sum(left_out.values()) <= 2 and used == 300
    off, _ = laid_on(made)
    assert math.sqrt((off**2).sum(axis=1).mean()) < 1.0
    # The claimed errors are of the size of the true ones: 33 numbers, in units of their error.
    errors = {p.name: p.error_mm for p in made.points}
    ratio = off / np.array([errors[n] for n in shape().names])[:, None]
    assert 0.6 < math.sqrt((ratio**2).mean()) < 1.6
    # The frame: between the eyes, and as the design's axes run.
    at = dict(zip(made.names, made.places()))
    assert sum(at[n] for n in ("eye_in_l", "eye_out_l", "eye_in_r", "eye_out_r")) == pytest.approx([0, 0, 0], abs=1e-5)
    assert at["ear_l"][0] > 40 and at["ear_r"][0] < -40 and at["nose"][2] > 15 and at["crown"][1] > 40


def test_the_zero_from_video_is_the_skulls_within_its_stated_error():
    """100 films of 30 sets, marks with 2 px of noise: each angle's miss is within its stated error about 68 times in 100, and
    within twice it about 95 times."""
    misses = []
    for seed in range(100):
        made = learn(*film(seed=seed, every=10)).shape
        misses.append(np.array(angles_off(made, shape())) / made.zero_error_deg)
        assert max(made.zero_error_deg) < 1.0
    misses = np.abs(misses)
    assert ((misses < 2).sum(axis=0) >= 89).all(), (misses < 2).sum(axis=0)
    assert (abs((misses < 1).sum(axis=0) - 68) <= 15).all(), (misses < 1).sum(axis=0)


def of(places, *sets_and_slots):
    """PLAN with the marks of `places` replaced by these pictures."""
    return [p for p in PLAN if p[2] not in places] + [(s, slot, place) for place in places for s, slot in sets_and_slots]


@pytest.mark.parametrize("plan, says", [
    (of(["ear_canal_l"]), "zero.ear_canal_l: is not marked"),
    (of(["ear_canal_l"], (0, LEFT)), "zero.ear_canal_l: cannot be located"),
    (of(["ear_canal_l"], (0, LEFT), (1, LEFT)), "zero.ear_canal_l: cannot be located"),  # two pictures, one pose
    (of(["ear_canal_r"], (0, RIGHT), (12, RIGHT)), "zero.ear_canal_r: is located to"),  # a few degrees apart
])
def test_a_zero_marked_in_too_few_poses_is_refused_by_its_place(plan, says):
    assert says in str(refused(learn, *film(plan=plan)))


def test_a_place_two_cameras_see_once_is_located():
    made = learn(*film(plan=of(["orbit_l"], (60, LEFT), (60, FRONT)))).shape
    assert (np.abs(angles_off(made, shape())) < 3 * np.array(made.zero_error_deg)).all()


def test_swapped_and_misplaced_marks_of_the_zero_are_refused():
    sets, zero = film(every=10)

    def with_places(swap, only=lambda spot: True):
        return [z._replace(place=other_side(z.place)) if z.place[:-2] in swap and only(z) else z for z in zero]

    assert refused(learn, sets, with_places(("orbit", "ear_canal"))).key == "eye_in_l"
    assert refused(learn, sets, with_places(("orbit",))).key == "zero.orbit_l"
    assert refused(learn, sets, with_places(("ear_canal",))).key == "eye_in_l"
    in_one = refused(learn, sets, with_places(("orbit",), lambda z: z[:2] == (6, FRONT)))
    assert "zero.orbit_l: its marks do not agree" in str(in_one)
    everything = [[s._replace(name=other_side(s.name)) for s in spots] for spots in sets]
    assert "mirrored" in str(refused(learn, everything, with_places(("orbit", "ear_canal"))))
    for bad in (zero[0], zero[0]._replace(set=30), zero[0]._replace(slot=5), zero[0]._replace(place="nose"),
                zero[0]._replace(slot=1, sigma_px=0.0)):
        assert refused(learn, sets, [*zero, bad]).key == f"zero[{len(zero)}]"


def other_side(name):
    return name[:-1] + {"l": "r", "r": "l"}[name[-1]] if name[-2:] in ("_l", "_r") else name


def test_a_point_swapped_in_a_tenth_of_the_sets_is_left_out_and_counted():
    """In every tenth set an eye's inner corner stands where the other eye's is, in every camera that sees both. These spots,
    and only they, are left out, and the shape is as good as without them."""
    sets, zero = film()
    swapped, wrong = [], 0
    for s, spots in enumerate(sets):
        at = {(spot.slot, spot.name): spot for spot in spots}
        out = []
        for spot in spots:
            other = at.get((spot.slot, "eye_in_r"))
            if s % 10 == 0 and spot.name == "eye_in_l" and other is not None:
                spot, wrong = spot._replace(x=other.x, y=other.y), wrong + 1
            out.append(spot)
        swapped.append(out)
    assert wrong > 60
    made, left_out, used = learn(swapped, zero)
    assert left_out["eye_in_l"] == pytest.approx(wrong, abs=2) and used == 300
    assert sum(left_out.values()) - left_out["eye_in_l"] <= 2
    off, _ = laid_on(made)
    assert math.sqrt((off**2).sum(axis=1).mean()) < 0.05


def test_a_point_mostly_far_off_is_named():
    """Wrong by 40 px at random in all but 5 sets: what is left does not hold the point."""
    sets, zero = film()
    rng = np.random.default_rng(5)
    noisy = [[z._replace(x=z.x + rng.normal(0, 40), y=z.y + rng.normal(0, 40)) if z.name == "crown" and s >= 5 else z
              for z in spots] for s, spots in enumerate(sets)]
    e = refused(learn, noisy, zero)
    assert "far-off" in str(e) and "crown" in str(e)


def test_sets_of_one_pose_are_refused_and_what_is_missing_is_said():
    e = refused(learn, *film([]))
    assert e.key == "sets" and "missing: sets with the head turned" in str(e)
    sinking = refused(learn, *film([E("sink", 0, 3, 30)]))  # moved, never turned
    assert "missing: sets with the head turned" in str(sinking)


def test_a_point_two_cameras_never_saw_at_once_is_named():
    script = [*MOVES, E("hide", 0, 3, names=("crown",), slot=0), E("hide", 0, 3, names=("crown",), slot=1)]
    e = refused(learn, *film(script))
    assert "crown seen by two cameras at once" in str(e) and "ear" not in str(e)


def test_sets_no_shape_can_come_from_are_refused():
    sets, zero = film()

    def with_names(change):
        return [[spot._replace(name=change(spot.name)) for spot in spots] for spots in sets]

    assert refused(learn, with_names(other_side), zero).key == "eye_in_l"
    assert "moves against the skull" in str(refused(learn, with_names(lambda n: "chin" if n == "nose" else n), zero))
    assert "no eye on the left" in str(refused(learn, with_names(lambda n: n.replace("eye_", "side_")), zero))
    assert "no set shows" in str(refused(learn, [[s for s in spots if s.slot == 0] for spots in sets], zero))
    assert refused(learn, [[]] * 300, zero).key == "sets"
    first = sets[0][0]
    for bad in (first, first._replace(slot=5), first._replace(slot=1, name="x", sigma_px=0.0),
                first._replace(slot=1, name="x", x=math.nan)):
        assert refused(learn, [[*sets[0], bad], *sets[1:]], zero).key == "sets[0]"
