"""The simulated head (`wl_xspectator/simhead.py`): where it is, what each camera sees of it, and its truth file. The signs
are the design's §4, checked in the pictures; the pixels are held to C++'s `Calibration::project`."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

import test_calibration as tc
from wl_xspectator import calibration, simhead, truth
from wl_xspectator.message import SLOTS
from wl_xspectator.rig import load_rig

ROOT = Path(__file__).resolve().parent.parent
FOLDER = ROOT / "tests" / "fixtures" / "head"
HEAD = simhead.SimHead.load(FOLDER / "shape.json", FOLDER / "outward.json")
NAMES = HEAD.shape.names
LEFT, RIGHT, FRONT = 0, 1, 4
E = simhead.Event


def draw(script, seconds=1.0, seed=1) -> simhead.HeadRun:
    return simhead.draw(script, tc.RIG, tc.example(), HEAD, seconds, seed)


def column(slot: int, name: str) -> int:
    return {LEFT: 0, RIGHT: 1, FRONT: 2}[slot] * len(NAMES) + NAMES.index(name)


def held(kind: str, amount: float) -> simhead.HeadRun:
    """A run whose set 50 is in the middle of the move."""
    return draw([E(kind, 0, 1, amount)])


def test_each_move_is_seen_as_the_design_says():
    """In the front camera's picture, by the design's words: turned to its left, the nose goes to the picture's right (the
    camera looks back at the animal); nodded up, it goes up; tilted toward its right shoulder, the crown goes left."""
    for kind, amount, name, axis, sign, number in (("turn", 20, "nose", "x", 1, 3), ("nod", 20, "nose", "y", -1, 4),
                                                   ("lean", 20, "crown", "x", -1, 5), ("sink", 20, "nose", "y", 1, 1)):
        run = held(kind, amount)
        at = getattr(run, axis)[:, column(FRONT, name)]
        assert (at[50] - at[0]) * sign > 30, kind
        want = np.zeros(6)
        want[number] = -20 if kind == "sink" else 20
        assert run.head[50] == pytest.approx(want) and run.head[0] == pytest.approx(np.zeros(6))


def test_the_keypoints_are_where_the_calibration_puts_the_true_head(tmp_path):
    """To 0.01 px, by C++'s projection of the points, placed here from the design's own formula,
    R = Ry(turn) Rx(-nod) Rz(tilt) and R p + t, written out."""
    run = draw([E("turn", 0, 0.9, 70), E("nod", 0.1, 1, -30), E("lean", 0, 1, 25), E("sink", 0.2, 0.8, 40)])
    asked, drawn = [], []
    for s in range(0, run.sets, 7):
        x, y, z, turn, nod, tilt = run.head[s]
        (ct, st), (cn, sn), (ci, si) = ((math.cos(math.radians(a)), math.sin(math.radians(a))) for a in (turn, nod, tilt))
        Ry = np.array([[ct, 0, st], [0, 1, 0], [-st, 0, ct]])
        Rx = np.array([[1, 0, 0], [0, cn, sn], [0, -sn, cn]])  # by -nod
        Rz = np.array([[ci, -si, 0], [si, ci, 0], [0, 0, 1]])
        for slot in (LEFT, RIGHT, FRONT):
            for p in HEAD.shape.points:
                asked.append([slot, *(Ry @ Rx @ Rz @ np.array(p.mm) + [x, y, z])])
                drawn.append([run.x[s, column(slot, p.name)], run.y[s, column(slot, p.name)]])
    said = tc.ask_cpp(tmp_path, tc.EXAMPLE, project=asked)["project"]
    np.testing.assert_allclose(np.array(drawn), np.array(said), atol=0.01)


def test_many_points_are_seen_as_one_is():
    """`Camera.sees_all` is `Camera.sees`, point by point, and NaN where that has no answer."""
    points = np.random.default_rng(4).uniform(-900, 900, (400, 3))
    # The last two: a lens whose model turns back on itself far out, and one that a tangential error folds.
    for camera in (*tc.example().cameras, *(tc.with_front(**lens).cameras[FRONT] for lens in (dict(k1=-0.5), dict(p1=0.4)))):
        pixels, by = camera.sees_all(points)
        for point, pixel, slope in zip(points, pixels, by):
            one = camera.sees(point)
            if one is None:
                assert np.isnan(pixel).all()
            else:
                np.testing.assert_allclose(pixel, one[0], rtol=1e-12)
                np.testing.assert_allclose(slope, one[1], rtol=1e-9, atol=1e-12)
        assert 0 < np.isnan(pixels[:, 0]).sum() < 400


def test_a_point_that_faces_away_is_hidden():
    still, turned = draw([]), held("turn", 60)
    assert still.visible[0, column(LEFT, "ear_l")] and not still.visible[0, column(RIGHT, "ear_l")]
    assert still.visible[0, column(RIGHT, "ear_r")] and not still.visible[0, column(LEFT, "ear_r")]
    assert all(still.visible[0, column(FRONT, n)] for n in ("nose", "eye_out_l", "eye_out_r"))
    # Turned 60 degrees to its left, it looks at the left camera: that one sees both eyes, the right one its right ear.
    assert turned.visible[50, column(LEFT, "eye_out_r")] and not still.visible[0, column(LEFT, "eye_out_r")]
    assert not turned.visible[50, column(RIGHT, "nose")] and turned.visible[50, column(RIGHT, "ear_r")]


def test_a_head_that_leaves_is_seen_by_none_and_comes_back():
    run = draw([E("leave", 0.2, 0.8, over_s=0.1)])
    assert not run.visible[35:66].any() and run.visible[0].any()
    assert np.array_equal(run.visible[0], run.visible[-1])
    assert run.head[50, 1] == -simhead.LEAVE_MM, "its true place is still known"
    inside = run.visible
    size = np.repeat([[c.width_px, c.height_px] for c in (tc.example().cameras[k] for k in (LEFT, RIGHT, FRONT))],
                     len(NAMES), axis=0)
    for at, side in ((run.x, size[:, 0]), (run.y, size[:, 1])):
        assert ((at >= -0.5) & (at < side - 0.5))[inside].all()


def test_the_script_hides_what_it_says():
    plain, run = draw([]), draw([E("hide", 0.2, 0.4, names=("nose",), slot=LEFT), E("hide", 0.6, 0.7)])
    changed = plain.visible & ~run.visible
    assert np.array_equal(np.flatnonzero(changed[:50].any(axis=1)), np.arange(20, 40))
    assert np.array_equal(np.flatnonzero(changed[30]), [column(LEFT, "nose")])
    assert not run.visible[60:70].any() and run.visible[70].any()
    assert np.array_equal(plain.x, run.x)


def test_the_truth_file_holds_the_head(tmp_path):
    run = held("turn", 30)
    truth.write(tmp_path / "truth.bin", run.truth())
    back = truth.read(tmp_path / "truth.bin")
    assert back.sets == run.sets == 100 and back.first_trigger == 0
    assert np.array_equal(back.head, run.head.astype(np.float32))
    assert np.array_equal(back.visible, run.visible)
    assert np.abs(back.x - run.x).max() < 0.001
    assert [len(names) for _, names in back.slots] == [11, 11, 0, 0, 11]


def test_the_noise_is_the_seeds():
    one, same, other = (draw([], seed=s).spots(0.5) for s in (1, 1, 2))
    assert one == same != other
    off = np.array([[spot.x, spot.y] for spots in one for spot in spots]) - np.array(
        [[x, y] for run in (draw([]),) for s in range(run.sets) for x, y in
         zip(run.x[s, run.visible[s]], run.y[s, run.visible[s]])])
    assert off.std() == pytest.approx(0.5, rel=0.05) and {spot.sigma_px for spots in one for spot in spots} == {0.5}


@pytest.mark.parametrize("bad", [
    dict(kind="jump", start_s=0, end_s=1), dict(kind="turn", start_s=0, end_s=1),
    dict(kind="leave", start_s=0, end_s=1, amount=3.0), dict(kind="turn", start_s=1, end_s=1, amount=3.0),
    dict(kind="turn", start_s=0, end_s=1, amount=math.nan), dict(kind="turn", start_s=0, end_s=1, amount=1.0, over_s=0),
    dict(kind="hide", start_s=0, end_s=1, slot=SLOTS), dict(kind="turn", start_s=0, end_s=1, amount=1.0, slot=1)])
def test_a_script_that_cannot_be_played_is_refused(bad):
    with pytest.raises(ValueError):
        E(**bad)


def test_what_does_not_belong_together_is_refused():
    with pytest.raises(ValueError, match="chin"):
        draw([E("hide", 0, 1, names=("chin",))])
    with pytest.raises(calibration.CalibrationError):
        simhead.draw([], load_rig(ROOT / "tests" / "fixtures" / "rig" / "small.toml"), tc.example(), HEAD, 1.0, 1)
    with pytest.raises(ValueError):
        draw([], seconds=0.001)
