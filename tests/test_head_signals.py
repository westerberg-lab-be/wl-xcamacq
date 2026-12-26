"""The signals that read the head (docs/contracts/signals.md, "The head"), in C++ and in the Python judge, which must say the
same of every set: each kind on, off and not measured, at the edges of its numbers (tests/fixtures/signals/head.toml). The
heads are scripted or random, and one test takes them from `HeadFit`. All of it is simulated."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
import pytest

import head_replay as hr
import measure_head as mh
import signals_replay as rp
import test_calibration as tc
from test_signals import _refused_alike, _sections, _with, _without
from wl_xspectator import linesref, message, pagemsg, signalsref, simrig
from wl_xspectator.calibration import file_text
from wl_xspectator.message import Status, Why

SIGNALS = rp.FIXTURES / "signals" / "head.toml"
NAMES = signalsref.signal_names(SIGNALS)
RATE = 100.0
OFF, ON, NM = 0, 1, 2
ONE = (1,) * message.SLOTS
RIG = signalsref.SignalsRig(ONE, tc.example(), hr.HEAD.shape)
LEFT, RIGHT, FRONT = hr.FACES


def the_table(names=NAMES) -> message.Table:
    return replace(hr.table(), signals=tuple(names))


SAME = "the same points"  # all that are seen but one
#: What a head rests on instead. "another point": as many as `SAME`, and another one missing.
OTHERS = ("a camera", "a point fewer", "another point", "a point left out", "a count the points do not bear out")


@dataclass(frozen=True)
class Resting(message.Head):
    """A head that rests on the points `on` says: `script` makes the points and the counts so."""

    on: str = SAME


def head(x=0.0, y=0.0, z=0.0, turn=0.0, nod=0.0, tilt=0.0, mm_error=0.2, deg_error=0.8,
         mm_fit=None, deg_fit=None, mm_noise=None, deg_noise=None, on=SAME) -> Resting:
    """`on`: `SAME` or one of `OTHERS`. `mm_error` and `deg_error` are the total errors, all of it noise unless the noise is
    given, and all of it the fit's unless that is."""
    mm_noise, deg_noise = (e if n is None else n for n, e in ((mm_noise, mm_error), (deg_noise, deg_error)))
    mm_fit, deg_fit = (e if f is None else f for f, e in ((mm_fit, mm_error), (deg_fit, deg_error)))
    numbers = [tuple(float(np.float32(v)) for v in three)
               for three in ((x, y, z), (mm_error,) * 3, (mm_fit,) * 3, (mm_noise,) * 3, (turn, nod, tilt), (deg_error,) * 3, (deg_fit,) * 3, (deg_noise,) * 3)]
    return Resting(0, 0, 0, 0, 0, 0, *numbers, on=on)


def none(why=Why.LIKELIHOOD) -> message.Head:
    return message.Head(NM, int(why))


@dataclass
class Script:
    """Heads, what the face cameras see of heads placed alike (`seen`, else the heads themselves), and each set's number."""

    heads: list
    points: np.ndarray
    status: np.ndarray
    sets: np.ndarray

    def without(self, sets) -> Script:
        keep = np.ones(len(self.heads), bool)
        keep[sets] = False
        return Script([h for h, k in zip(self.heads, keep) if k], self.points[keep], self.status[keep], self.sets[keep])


def script(heads, seen=None, status=None) -> Script:
    """`seen`: per set the turn of the head the cameras see, or None for an empty chair; else that of the head."""
    turns = [h.deg[0] if h.state == OFF else None for h in heads] if seen is None else list(seen)
    drawn = hr.draw(np.array([[0, 0, 0, 0.0 if t is None else t, 0, 0] for t in turns], float))
    drawn.seen[[t is None for t in turns]] = False
    if status is not None:
        drawn.status[:] = status
    heads = [resting(h, drawn, k) if isinstance(h, Resting) else h for k, h in enumerate(heads)]
    return Script(heads, hr.keypoints(drawn), drawn.status, np.arange(len(heads)))


def resting(h: Resting, drawn: hr.Drawn, k: int) -> Resting:
    """Set `k`'s points as `h.on` says, and the head's cameras and counts from them, as `HeadFit` gives them."""
    there = drawn.seen[k] & (drawn.status[k] == Status.MEASURED)[:, None]
    first, second = (np.argwhere(there)[:2].tolist() + [None] * 2)[:2]
    for spot in {"a point fewer": (first, second), "another point": (second,)}.get(h.on, (first,)):
        if spot is not None:
            drawn.seen[k][tuple(spot)] = False
    if h.on == "a camera":
        drawn.seen[k, FRONT] = False
    there = drawn.seen[k] & (drawn.status[k] == Status.MEASURED)[:, None]
    return replace(h, cameras=sum(1 << int(c) for c in np.flatnonzero(there.any(axis=1))),
                   used=int(there.sum()) + (h.on == "a count the points do not bear out"), left_out=int(h.on == "a point left out"))


def inputs_of(s: Script) -> rp.Inputs:
    start = s.sets.astype(np.int64) * round(1e9 / RATE)
    return rp.Inputs(s.sets.astype(np.uint64), start, start + 1_000_000, s.status, s.points,
                     np.zeros((len(s.sets), 0), np.float32))


def judge(tmp_path: Path, s: Script, path: Path = SIGNALS, every=ONE, more=(), **options) -> dict[str, list[tuple[int, int]]]:
    """What both say of each signal, set by set: (state, why)."""
    table = the_table(signalsref.signal_names(path))
    inputs = inputs_of(s)
    said = rp.cpp(tmp_path, path, table, RATE, inputs, heads=s.heads, every=every, more=[*hr.head_files(tmp_path), *more],
                  **options)
    rp.assert_same(said, rp.python(signalsref.load(path, table), RATE, inputs, heads=s.heads, rig=replace(RIG, every=every)))
    return {name: list(zip(said.state[:, k].tolist(), said.why[:, k].tolist())) for k, name in enumerate(table.signals)}


def changed(tmp_path: Path, *settings) -> Path:
    text = SIGNALS.read_text()
    for section, key, value in settings:
        text = _with(text.replace(f"[signal.{section}]  #", f"[signal.{section}]\n#"), f"signal.{section}", key, value)
    path = tmp_path / "signals.toml"
    path.write_text(text)
    return path


# ---- facing ---------------------------------------------------------------------------------------------------------


def turn_to(x: float) -> float:
    """The turn of a head at the origin whose line meets the screen `x` mm to the animal's right."""
    return -math.degrees(math.atan2(x, 570.0))


@pytest.mark.parametrize("turn, nod, screen, target", [
    (0.0, 0.0, ON, OFF),
    (turn_to(50.1), 0.0, ON, ON), (turn_to(49.9), 0.0, ON, OFF),
    (turn_to(249.9), 0.0, ON, ON), (turn_to(250.1), 0.0, ON, OFF),
    (turn_to(-150.0), 0.0, ON, OFF),  # its left, not its right
    (turn_to(319.9), 0.0, ON, OFF), (turn_to(320.1), 0.0, OFF, OFF),
    (0.0, math.degrees(math.atan2(189.9, 570.0)), ON, OFF), (0.0, math.degrees(math.atan2(190.1, 570.0)), OFF, OFF),
    (90.0, 0.0, OFF, OFF), (120.0, 0.0, OFF, OFF), (180.0, 0.0, OFF, OFF),  # along the screen, and away from it
])
def test_facing_is_where_the_head_line_meets_the_screen(tmp_path, turn, nod, screen, target):
    said = judge(tmp_path, script([head(turn=turn, nod=nod), head(turn=turn, nod=nod, tilt=30.0)]))
    assert said["facing_screen"] == [(screen, 0)] * 2, "a tilt does not move the line"
    assert said["facing_target"] == [(target, 0)] * 2


def test_facing_starts_from_where_the_head_is(tmp_path):
    """Straight ahead from 100 mm to the animal's right (x to its left) is 100 mm to the right on the screen."""
    said = judge(tmp_path, script([head(x=-100.0), head(x=100.0)]))
    assert said["facing_target"] == [(ON, 0), (OFF, 0)]


def test_facing_counts_every_error_and_only_measures_with_it(tmp_path):
    """The angle's and the place's total errors, together against 4 degrees. The shape's zero is in the angle's already, and is not
    counted twice. One at the area's edge that could be outside is still on."""
    place, least = 10.0, 4.0
    both = math.sqrt(4.0**2 - math.degrees(math.atan2(place, 570.0)) ** 2)
    edge = turn_to(50.1)
    heads = [head(turn=edge, mm_error=0.0, deg_error=least - 0.001), head(turn=edge, mm_error=0.0, deg_error=least + 0.001),
             head(mm_error=place, deg_error=both - 0.001), head(mm_error=place, deg_error=both + 0.001),
             head(turn=120.0, mm_error=0.0, deg_error=least + 0.001)]
    said = judge(tmp_path, script(heads))
    assert said["facing_target"] == [(ON, 0), (NM, 11), (OFF, 0), (NM, 11), (NM, 11)]
    # The turn's and the nod's errors, the larger of the two; the tilt's says nothing of the line.
    one = [replace(head(), deg_error=e) for e in ((4.1, 0.5, 0.5), (0.5, 4.1, 0.5), (0.5, 0.5, 4.1))]
    assert judge(tmp_path, script(one))["facing_target"] == [(NM, 11), (NM, 11), (OFF, 0)]


# ---- head_in --------------------------------------------------------------------------------------------------------


def test_in_place_is_inside_the_box_its_faces_included(tmp_path):
    heads = [head()] + [head(**{axis: sign * at}) for axis in "xyz" for sign in (-1, 1) for at in (30.0, 30.01)]
    said = judge(tmp_path, script(heads))
    assert said["in_place"] == [(ON, 0)] + [(ON, 0), (OFF, 0)] * 6
    assert judge(tmp_path, script([head(mm_error=3.0), head(mm_error=3.01)]))["in_place"] == [(ON, 0), (NM, 11)]


def test_a_boxs_corners_may_come_in_any_order(tmp_path):
    path = changed(tmp_path, ("in_place", "box", "[[30.0, -30.0, 30.0], [-30.0, 30.0, -30.0]]"))
    assert judge(tmp_path, script([head(), head(z=31.0)]), path)["in_place"] == [(ON, 0), (OFF, 0)]


# ---- head_still -----------------------------------------------------------------------------------------------------


def test_still_holds_once_the_head_is_known_for_its_time(tmp_path):
    said = judge(tmp_path, script([head(turn=179.0 if s % 2 else -179.0) for s in range(40)]))["still"]
    assert said == [(NM, 1)] * 20 + [(ON, 0)] * 20, "two degrees the short way round, over the jump of the turn"


@pytest.mark.parametrize("number", ["x", "y", "z", "turn", "nod", "tilt"])
def test_a_movement_ends_still_only_beyond_what_noise_gives(tmp_path, number):
    """10 mm or degrees may pass; up to 5 errors of the difference more it cannot be told; then it has moved. It has until
    the head before the movement is older than for_ms."""
    error = {"mm_error": 0.8, "deg_error": 0.8}
    noise = 5 * math.sqrt(2) * 0.8
    for by, after in ((9.99, (ON, 0)), (10.01, (NM, 11)), (10 + noise - 0.01, (NM, 11)), (10 + noise + 0.01, (OFF, 0))):
        heads = [head(**error)] * 30 + [head(**{number: by}, **error)] * 30
        said = judge(tmp_path, script(heads, seen=[0.0] * 60))["still"]
        assert said[20:30] == [(ON, 0)] * 10
        assert set(said[30:50]) == {after}, by
        assert said[50:] == [(ON, 0)] * 10, "still again, where it is now"


def test_a_slow_drift_is_seen_over_the_whole_time(tmp_path):
    said = judge(tmp_path, script([head(x=1.0 * s) for s in range(60)]))["still"]
    assert set(said[25:]) == {(OFF, 0)}, "20 mm in 200 ms, though 1 mm a set"


def test_still_needs_the_head_in_every_set_of_its_time(tmp_path):
    """One set lost, never come, or too rough is enough: what the head did then is not known. Its reason stays until that set is
    older than for_ms."""
    rest = script([head()] * 100)
    said = judge(tmp_path, rest.without([40]))["still"]
    assert said[39:61] == [(ON, 0)] + [(NM, 1)] * 20 + [(ON, 0)], "a set that never came: no picture"
    for gone, why in ((none(), 7), (none(Why.LAMP), 2), (head(deg_error=2.01), 11), (head(mm_error=2.01), 11)):
        for lost in (range(40, 41), range(40, 60)):
            heads = [gone if s in lost else head() for s in range(100)]
            said = judge(tmp_path, script(heads, seen=[0.0] * 100))["still"]
            until = lost[-1] + 21
            assert said[39:until + 1] == [(ON, 0)] + [(NM, why)] * (until - 40) + [(ON, 0)], (why, lost)


def test_a_glimpse_now_and_then_is_not_still(tmp_path):
    """Two glimpses 200 ms apart, or one set in every twenty, say nothing of the time between; two far apart do say that it moved."""
    heads = [head() if s <= 20 or s == 40 else none() for s in range(41)]
    assert judge(tmp_path, script(heads, seen=[0.0] * 41))["still"][40] == (NM, 7)
    heads = [head() if s % 20 == 0 else none() for s in range(101)]
    assert set(judge(tmp_path, script(heads, seen=[0.0] * 101))["still"]) == {(NM, 1), (NM, 7)}
    heads = [head(x=50.0) if s >= 30 else head() if s < 25 else none() for s in range(60)]
    assert judge(tmp_path, script(heads, seen=[0.0] * 60))["still"][30] == (OFF, 0)


def test_the_sets_no_face_camera_was_due_in_are_no_gap(tmp_path):
    """The left camera in each third set, the others in each second: 1, 5, 7, 11, ... are nobody's, whether their record came
    or not. A due one that never came is a gap. A camera that the stereoscope blocks is due in none."""
    every = (3, 2, 1, 1, 2)
    due = [s % 2 == 0 or s % 3 == 0 for s in range(100)]
    s = script([head() if d else none(Why.CAMERA) for d in due], seen=[0.0] * 100)
    for slot in hr.FACES:
        s.status[np.arange(100) % every[slot] > 0, slot] = Status.NOT_DUE
    assert set(judge(tmp_path, s, every=every)["still"][20:]) == {(ON, 0)}
    came = s.without([k for k in range(100) if not due[k]])
    assert set(judge(tmp_path, came, every=every)["still"][14:]) == {(ON, 0)}
    said = judge(tmp_path, came.without([26]), every=every)["still"]  # set 39, a multiple of 3 alone
    assert came.sets[26] == 39 and said[25] == (ON, 0) and said[26] == (NM, 1) and said[-1] == (ON, 0)
    blocked = s.without([k for k in range(100) if k % 2])
    blocked.status[:, LEFT] = Status.BLOCKED
    assert set(judge(tmp_path, blocked, every=every)["still"][10:]) == {(ON, 0)}


def test_a_time_between_two_pictures_starts_at_the_picture_before_it(tmp_path):
    """200 ms are 20 sets; with a picture in each third, the head must be known from the one 21 sets back."""
    every = (3, 3, 1, 1, 3)
    s = script([head()] * 60).without([k for k in range(60) if k % 3])
    assert judge(tmp_path, s, every=every)["still"] == [(NM, 1)] * 7 + [(ON, 0)] * 13


# ---- head_turning ---------------------------------------------------------------------------------------------------


def ramp(rate: float, start=0.0, sets=60, **more) -> list:
    return [head(turn=(start + rate * s / RATE + 180) % 360 - 180, **more) for s in range(sets)]


def test_turning_is_faster_than_its_number_and_than_noise(tmp_path):
    """Over 200 ms, 50 degrees a second is 10 degrees; the noise of two heads adds 5 of the difference's errors."""
    noise = 5 * math.sqrt(2) * 0.8 / 0.2  # degrees a second
    for rate, then in ((49.9, (OFF, 0)), (50.1, (NM, 11)), (50 + noise - 0.1, (NM, 11)), (50 + noise + 0.1, (ON, 0))):
        for way in (1, -1):
            said = judge(tmp_path, script(ramp(way * rate, start=170.0), seen=[0.0] * 60))["turning"]
            assert said[0] == (NM, 1), "one head says nothing of turning"
            assert set(said[20:]) == {then}, rate


def test_a_jump_at_the_end_is_no_turning_when_the_whole_window_is_slow(tmp_path):
    """8 degrees between the last two of the heads on the same points are fast. But the oldest head of the window, on other points, says 0
    degrees in 200 ms: not turning."""
    heads = [head(turn=8.0, on="another point")] * 28 + [head(turn=0.0)] * 2 + [head(turn=8.0)]
    heads = [replace(h, deg_error=(0.2,) * 3, deg_fit=(0.2,) * 3, deg_noise=(0.2,) * 3) for h in heads]
    said = judge(tmp_path, script(heads, seen=[0.0] * 31))["turning"]
    assert said[30] == (OFF, 0)
    # The same end after a window that began as far away is one.
    heads[:28] = [replace(h, deg=(-8.0, 0.0, 0.0)) for h in heads[:28]]
    assert judge(tmp_path, script(heads, seen=[0.0] * 31))["turning"][30] == (ON, 0)


def test_toward_and_away_are_from_the_screens_center(tmp_path):
    there = script(ramp(-200.0, start=60.0, sets=61))  # from 60 left, past the center at set 30, to 60 right
    said = judge(tmp_path, there)
    assert set(said["turning"][20:]) == {(ON, 0)}
    assert set(said["turning_toward"][20:31]) == {(ON, 0)} == set(said["turning_away"][50:])
    assert set(said["turning_toward"][50:]) == {(OFF, 0)} == set(said["turning_away"][20:31])
    aside = script([replace(h, mm=(-300.0, 0.0, 0.0)) for h in ramp(200.0, start=0.0, sets=12)])
    said = judge(tmp_path, aside)  # from the animal's right the center is to the left: +27.8 degrees
    assert said["turning_toward"][11] == (ON, 0) and said["turning_away"][11] == (OFF, 0)


def test_turning_is_not_judged_over_a_gap_longer_than_its_window(tmp_path):
    moving = script(ramp(200.0, start=-100.0, sets=60), seen=[0.0] * 60)
    assert judge(tmp_path, moving.without(slice(21, 40)))["turning"][21] == (ON, 0)  # 20 sets after
    assert judge(tmp_path, moving.without(slice(21, 41)))["turning"][21] == (NM, 1)  # 21
    heads = ramp(200.0, start=-100.0, sets=60)
    heads[20:45] = [none()] * 25
    said = judge(tmp_path, script(heads, seen=[0.0] * 60))["turning"]
    assert said[20:46] == [(NM, 7)] * 26, "with no head in the window it is not known, never off"


def test_a_resting_head_with_the_claimed_noise_neither_moves_nor_turns(tmp_path):
    """Ten simulated minutes at rest, each number off by its claimed error: still, and not turning, in every set. An error
    that large would pass 10 degrees in 200 ms by itself now and then, had it not been allowed for."""
    rng = np.random.default_rng(3)
    n = 60_000
    off = rng.normal(0, 1, (n, 6)) * 1.9
    heads = [head(*o, mm_error=1.9, deg_error=1.9) for o in off]
    quiet = script([head()] * 1)
    many = Script(heads, np.repeat(quiet.points, n, axis=0), np.repeat(quiet.status, n, axis=0), np.arange(n))
    said = judge(tmp_path, many)
    assert {state for name in ("still", "turning", "turning_toward", "turning_away") for state, _ in said[name][20:]
            if name != "still" or state != ON} <= {OFF, NM}
    assert (OFF, 0) not in said["still"][20:], "noise is no movement"
    for name in ("turning", "turning_toward", "turning_away"):
        assert (ON, 0) not in said[name], "noise is no turning"
    assert (NM, 11) in said["turning"], "the noise alone did pass 10 degrees"


# ---- turned ---------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("sign, on, off", [(1, "turned_left", "turned_right"), (-1, "turned_right", "turned_left")])
def test_a_face_lost_after_a_turn_is_turned_away_to_that_side(tmp_path, sign, on, off):
    heads = [head(turn=sign * 59.9), head(turn=sign * 60.1), head(turn=sign * 100.0)] + [none()] * 60
    said = judge(tmp_path, script(heads, seen=[sign * 59.9, sign * 60.1, sign * 100.0] + [sign * 120.0] * 60))
    assert said[on][:3] == [(OFF, 0), (ON, 0), (ON, 0)] and said[off][:3] == [(OFF, 0)] * 3
    assert said[on][3:53] == [(ON, 0)] * 50 and said[off][3:53] == [(OFF, 0)] * 50, "the last direction is 500 ms old"
    assert said[on][53:] == [(NM, 7)] * 10 == said[off][53:], "and now older"


@pytest.mark.parametrize("why, last, seen, status", [
    ("the last direction was not far enough", 59.0, 120.0, None),
    ("the cameras see the other side", 80.0, -120.0, None),
    ("an empty chair", 80.0, None, None),
    ("both side cameras see as much", 80.0, "front", None),
    ("no direction before it", None, 120.0, None),
])
def test_without_evidence_it_is_not_turned_away(tmp_path, why, last, seen, status):
    first = none() if last is None else head(turn=last)
    s = script([first, none()], seen=[last, None if seen == "front" else seen])
    if seen == "front":  # one point in each side camera, at the floor
        for slot in (LEFT, RIGHT):
            s.points[1, _point(slot, "nose")] = (100.0, 100.0, 0.5)
    if status is not None:
        s.status[1] = status
    said = judge(tmp_path, s)
    assert said["turned_left"][1] == said["turned_right"][1] == (NM, 7), why


@pytest.mark.parametrize("status, why", [(1, 1), (2, 1), (3, 2), (4, 3), (5, 7), (6, 10)])
@pytest.mark.parametrize("slot", [LEFT, RIGHT])
def test_a_side_camera_without_a_picture_says_nothing_of_the_side(tmp_path, status, why, slot):
    """Neither the camera on the side it turned to nor the other one: a camera that gave no picture sees no fewer points, it says
    nothing. The reason is that camera's; one that was only not due has none, and the head's is given."""
    s = script([head(turn=80.0), none(), none()], seen=[80.0, 120.0, 120.0])
    s.status[1, slot] = status
    s.points[1, _point(slot, hr.HEAD.shape.names[0]):][: len(hr.HEAD.shape.names)] = (math.nan, math.nan, 0)
    path = tmp_path / "with_any.toml"
    path.write_text(SIGNALS.read_text() + ANY_TURNED)
    said = judge(tmp_path, s, path)
    for name in ("turned_left", "turned_right", "turned"):
        assert said[name][1] == (NM, why), name
    assert (said["turned_left"][2], said["turned_right"][2]) == ((ON, 0), (OFF, 0)), "with both pictures it is known again"


def test_with_both_side_cameras_out_the_lowest_reason_is_given(tmp_path):
    s = script([head(turn=80.0), none()], seen=[80.0, 120.0])
    s.status[1] = (6, 3, 5, 5, 0)
    said = judge(tmp_path, s)
    assert said["turned_left"][1] == said["turned_right"][1] == (NM, 2)


ANY_TURNED = """
[signal.turned]
kind = "any"
of = ["turned_left", "turned_right"]
on_after_ms = 0.0
off_after_ms = 0.0
"""


def _point(slot: int, name: str) -> int:
    before = sum(len(hr.HEAD.shape.names) for k in hr.FACES if k < slot)
    return before + hr.HEAD.shape.names.index(name)


def test_one_steady_point_is_enough_and_an_unsteady_one_is_not(tmp_path):
    for likelihood, state in ((0.5, ON), (0.49, NM)):
        s = script([head(turn=80.0), none()], seen=[80.0, None])
        s.points[1, _point(LEFT, "ear_l")] = (100.0, 100.0, likelihood)
        assert judge(tmp_path, s)["turned_left"][1][0] == state


def test_a_head_too_rough_gives_no_side_and_no_last_direction(tmp_path):
    said = judge(tmp_path, script([head(turn=80.0, deg_error=3.01), none()], seen=[80.0, 120.0]))
    assert said["turned_left"] == [(NM, 11), (NM, 7)] == said["turned_right"]


# ---- Which of the two errors ----------------------------------------------------------------------------------------


def test_against_the_world_the_total_error_counts_and_for_a_change_the_noise(tmp_path):
    """Where the head is or points is off by the fixed offset too; between two heads of one session that offset cancels. Its limits
    (`error_most`): 4 and 3 degrees and 3 mm, 2 for still and for turning."""
    fixed = head(mm_error=9.0, deg_error=9.0, mm_noise=0.2, deg_noise=0.8)
    said = judge(tmp_path, script([fixed] * 25))
    for name in ("facing_screen", "facing_target", "in_place", "turned_left", "turned_right"):
        assert said[name][-1] == (NM, 11), name
    assert said["still"][-1] == (ON, 0)
    assert {said[name][-1] for name in ("turning", "turning_toward", "turning_away")} == {(OFF, 0)}
    # What passes as a movement goes by the noise too: 10 degrees and 5 errors of the difference more.
    for by, state in ((15.0, NM), (16.0, OFF)):
        heads = [fixed] * 25 + [replace(fixed, deg=(by, 0.0, 0.0))]
        assert judge(tmp_path, script(heads, seen=[0.0] * 26))["still"][-1][0] == state


UNKNOWN = ("a point left out", "a count the points do not bear out")
FIXED = {"mm_error": 9.0, "deg_error": 9.0, "mm_fit": 1.5, "deg_fit": 1.5, "mm_noise": 0.2, "deg_noise": 0.2}
# By the noise 1.41 more may pass, by the fit's error 10.61, and by the total, which never counts here, 63.6.


@pytest.mark.parametrize("on", OTHERS)
@pytest.mark.parametrize("where", ["the last", "one between"])
def test_heads_on_other_points_are_still_by_the_fits_error(tmp_path, on, where):
    """Their fixed errors are others and need not cancel, so what one of them alone shows is no movement within the fit's error. One set in the
    window is enough. A movement beyond that is off all the same."""
    for by, same, other in ((9.0, (ON, 0), (ON, 0)), (12.0, (OFF, 0), (NM, 11)), (20.5, (OFF, 0), (NM, 11)), (20.7, (OFF, 0), (OFF, 0))):
        for of in (SAME, on):
            for number in ("x", "tilt"):
                k = 30 if where == "the last" else 20
                heads = [head(**{number: by if s == k else 0.0}, **FIXED) for s in range(31)]
                heads[k] = replace(heads[k], on=of)
                said = judge(tmp_path, script(heads, seen=[0.0] * 31))["still"]
                assert said[30] == (same if of == SAME else other), (by, of, number)


@pytest.mark.parametrize("on", OTHERS)
def test_heads_on_other_points_turn_by_the_fits_error(tmp_path, on):
    """The last head and the oldest of the window, set 10 for set 30. When the oldest rests on other points, set 11 still shows the turn."""
    for by, same, other in ((9.0, (OFF, 0), (OFF, 0)), (12.0, (ON, 0), (NM, 11)), (20.5, (ON, 0), (NM, 11)), (20.7, (ON, 0), (ON, 0))):
        for k, then in ((None, same), (30, other), (10, same), (20, same)):
            heads = [head(**FIXED)] * 30 + [head(turn=by, **FIXED)]
            if k is not None:
                heads[k] = replace(heads[k], on=on)
            assert judge(tmp_path, script(heads, seen=[0.0] * 31))["turning"][30] == then, (by, k)


@pytest.mark.parametrize("on", OTHERS)
def test_among_heads_on_other_points_those_on_the_same_still_show_a_movement(tmp_path, on):
    """Every second head rests on other points, with a jump of 5 degrees that is no movement. The heads that rest on the same points as the
    last one tell a real movement from it by their noise, also when the fit's error is above `error_most`."""
    rough = {**FIXED, "deg_fit": 2.1}
    for errors, rest in ((FIXED, (ON, 0)), (rough, (NM, 11))):
        def turn(s: int, by: float) -> message.Head:
            return head(turn=by + 5.0 * (s % 2), **errors, on=on if s % 2 else SAME)
        said = judge(tmp_path, script([turn(s, 12.0 if s > 40 else 0.0) for s in range(80)], seen=[0.0] * 80))
        assert set(said["still"][20:41]) == {rest}
        assert set(said["turning"][20:41:2]) == {(OFF, 0)}, "the oldest of its window is on the same points"
        after = (NM, 11) if on in UNKNOWN else (OFF, 0)
        assert said["still"][41] == said["still"][43] == after and said["still"][42] == (OFF, 0)
        assert said["turning"][42] == (ON, 0)


@pytest.mark.parametrize("on", UNKNOWN)
def test_where_the_points_are_not_known_in_every_set_the_fits_error_counts(tmp_path, on):
    """The message does not say which point was left out, nor what a count holds that its keypoints do not: it need not be the same."""
    out = [head(**FIXED, on=on)] * 30 + [head(turn=12.0, **FIXED, on=on)]
    said = judge(tmp_path, script(out, seen=[0.0] * 31))
    assert said["still"][30] == (NM, 11) == said["turning"][30]


def test_a_point_exactly_at_the_floor_is_one_the_head_rests_on(tmp_path):
    """As `HeadFit` takes it. Were it not counted, the points would not be known, and the turn not be told from a jump between points."""
    s = script([head(**FIXED)] * 30 + [head(turn=12.0, **FIXED)], seen=[0.0] * 31)
    first = np.flatnonzero(s.points[0, :, 2] == rp.LIKELY)[0]
    s.points[:, first, 2] = signalsref.load(SIGNALS, the_table()).head.likelihood_floor
    said = judge(tmp_path, s)
    assert said["still"][30] == (OFF, 0) and said["turning"][30] == (ON, 0)


@pytest.mark.parametrize("status", [Status.NOT_DUE, Status.BLOCKED])
def test_a_camera_that_was_not_measured_gives_the_head_no_points(tmp_path, status):
    """Whatever its keypoints say: `HeadFit` does not take them."""
    heads = [head(**FIXED)] * 30 + [head(turn=12.0, **FIXED)]
    without = np.zeros(message.SLOTS, np.uint8)
    without[[2, 3]], without[FRONT] = Status.NOT_DUE, status
    s, all_there = script(heads, seen=[0.0] * 31, status=without), script(heads, seen=[0.0] * 31)
    front = slice(2 * s.points.shape[1] // 3, None)  # the last of the three face cameras in the table
    assert np.isnan(s.points[:, front, 0]).all() and (all_there.points[:, front, 2] == rp.LIKELY).any()
    s.points[:, front] = all_there.points[:, front]
    said = judge(tmp_path, s)
    assert said["still"][30] == (OFF, 0) and said["turning"][30] == (ON, 0)


def test_the_error_a_comparison_goes_by_is_held_against_error_most(tmp_path):
    """`error_most` is 2 here. Heads on the same points are held to it by their noise; heads on other points by the fit's error, also of a set that
    is not the last; and the lowest reason is still the one given."""
    rough = {**FIXED, "mm_fit": 2.1, "deg_fit": 2.1}
    for name, answer in (("still", ON), ("turning", OFF)):
        same = [head(**rough)] * 31
        assert judge(tmp_path, script(same, seen=[0.0] * 31))[name][30] == (answer, 0)
        for by in (0.0, 80.0):
            heads = same[:30] + [head(turn=by, **FIXED, on="a camera")]
            assert judge(tmp_path, script(heads, seen=[0.0] * 31))[name][30] == (NM, 11)
    heads = [head(**rough)] * 15 + [none()] + [head(**rough)] * 14 + [head(**rough, on="a camera")]
    assert judge(tmp_path, script(heads, seen=[0.0] * 31))["still"][30] == (NM, 7)


def test_a_head_at_rest_is_not_off_when_the_front_camera_comes_and_goes(tmp_path):
    """The heads that `HeadFit` finds, 20 rigs with a scan's shape, the front camera in every second set, 2 mm and 2 degrees over 0.5 s: the head
    jumps when it rests on other points. The limit, 0 of 30,000 sets, is the coordinator's, from before this was built."""
    off = turning = on = asked = 0
    (tmp_path / "rig.calibration.json").write_text(file_text(tc.example()))
    most = np.array([30, 30, 30, 60, 25, 15])
    for seed in range(20):
        rig, rng = mh.scan(tmp_path, tc.example(), seed, 2.0), np.random.default_rng([seed, 9])
        true = hr.draw(np.repeat(rng.uniform(-most, most, (3, 6)), 600, axis=0))
        _, state, _ = mh.signal_states(rig, mh.without_front(true.moved(mh.noise(rng, true.pixels.shape, 2.0))))
        state = state[np.tile(np.arange(600) >= 100, 3)]  # the first second still looks back at the pose before
        still = [name.startswith("still") for name in mh.SIGNALS]
        off, turning = off + (state[:, still] == OFF).sum(), turning + (state[:, np.invert(still)] == ON).sum()
        on, asked = on + (state[:, 0] == ON).sum(), asked + len(state)
    assert asked == 30_000 and on > 0
    assert (off, turning) == (0, 0)


@pytest.mark.parametrize("made_from", ["scan", "video"])
def test_a_head_at_rest_is_not_off_when_points_come_and_go(tmp_path, made_from):
    """The side cameras alone, each point under the floor in 5 of 100 sets: two sets that each miss another one rest on as many points, and not on the
    same. The limit is the one above: 0 of 30,000."""
    off = turning = on = asked = 0
    (tmp_path / "rig.calibration.json").write_text(file_text(tc.example()))
    for seed in range(20):
        make = mh.scan if made_from == "scan" else lambda *a: mh.learn(*a, every=10)
        states = mh.flickering(make(tmp_path, tc.example(), seed, 2.0), np.random.default_rng([seed, 9]))
        still = [name.startswith("still") for name in mh.SIGNALS]
        off, turning = off + (states[:, still] == OFF).sum(), turning + (states[:, np.invert(still)] == ON).sum()
        on, asked = on + (states[:, 0] == ON).sum(), asked + len(states)
    assert asked == 30_000 and on > 0
    assert (off, turning) == (0, 0)


# ---- What all of them share -----------------------------------------------------------------------------------------


@pytest.mark.parametrize("why", [Why.CAMERA, Why.LAMP, Why.MODEL, Why.LIKELIHOOD])
def test_a_head_not_measured_is_said_with_its_reason(tmp_path, why):
    said = judge(tmp_path, script([head()] * 30 + [none(why)] * 3))
    assert {name: set(said[name][30:]) for name in NAMES} == {name: {(NM, int(why))} for name in NAMES}


def test_a_blocked_face_is_blocked_whatever_the_head_says(tmp_path):
    status = np.array([[6, 6, 5, 5, 6]] * 3, np.uint8)
    for said_of_it in (none(Why.CAMERA), head(turn=80.0)):
        said = judge(tmp_path, script([said_of_it] * 3, seen=[80.0] * 3, status=status))
        assert {pair for name in NAMES for pair in said[name]} == {(NM, 10)}


def test_a_set_no_face_camera_is_due_in_keeps_every_state(tmp_path):
    """Every face camera on each second set, or on each second with one blocked for good: as at full rate."""
    turn = [40.0 * math.sin(s / 15) for s in range(120)]
    full = judge(tmp_path, script([head(turn=t) for t in turn]))
    for idle in ((5, 5, 5, 5, 5), (6, 5, 5, 5, 5)):
        s = script([head(turn=t) if k % 2 == 0 else none(Why.CAMERA) for k, t in enumerate(turn)], seen=turn)
        s.status[1::2] = idle
        s.status[::2, 0] = idle[0] if idle[0] == 6 else 0
        said = judge(tmp_path, s, every=(2, 2, 1, 1, 2))
        for name in NAMES:
            assert said[name][1::2] == said[name][::2], name
        assert said["facing_target"][::2] == full["facing_target"][::2]


def test_without_a_calibration_or_a_shape_nothing_is_measured(tmp_path):
    bare = replace(the_table(), head=message.HeadEntry())
    s = script([none(Why.NOT_CALIBRATED)] * 3, seen=[0.0] * 3)
    said = rp.cpp(tmp_path, SIGNALS, bare, RATE, inputs_of(s), heads=s.heads)
    rp.assert_same(said, rp.python(signalsref.load(SIGNALS, bare), RATE, inputs_of(s), heads=s.heads))
    assert (said.state == NM).all() and (said.why == 5).all()


def test_random_heads_are_judged_alike(tmp_path):
    """Two minutes of a head that wanders, stops, is lost, blocked, too rough, seen from behind and not due, with sets that
    never came and the holds of the signal file changed: C++ and Python say the same of every set, and each kind is on, off
    and not measured for more than one reason."""
    rng = np.random.default_rng(8)
    n = 12_000
    speed = np.repeat(rng.choice([0.0, 0.0, 0.3, 1.5], n // 100), 100)
    turn = np.cumsum(speed * np.repeat(rng.choice([-1, 1], n // 100), 100) + rng.normal(0, 0.05, n))
    turn = (turn + 180) % 360 - 180
    place = np.cumsum(rng.normal(0, 1, (n, 3)) * speed[:, None], axis=0)
    place = 60 * np.sin(place / 60)
    error = np.repeat(rng.choice([0.3, 0.8, 1.8, 5.0], n // 50, p=[0.4, 0.4, 0.15, 0.05]), 50)
    gone = np.abs(turn) > 110
    gone |= np.repeat(rng.random(n // 40) < 0.05, 40)
    fits, parts = (np.repeat(rng.choice([1.0, 0.2, 0.7], n // 50), 50) for _ in range(2))  # how much of the error is the fit's, and of that noise
    ons = np.repeat(rng.choice([SAME, *OTHERS], n // 25, p=[0.75] + [0.05] * 5), 25).tolist()
    heads = [none(rng.choice([1, 2, 7])) if g else head(*p, t, 10 * math.sin(k / 90), 5 * math.sin(k / 70), e, e, e * fit, e * fit, e * fit * part, e * fit * part, on)
             for k, (g, p, t, e, fit, part, on) in enumerate(zip(gone, place, turn, error, fits, parts, ons))]
    s = script(heads, seen=[None if g and rng.random() < 0.1 else t for g, t in zip(gone, turn)])
    s.status[np.arange(n) % 3 > 0, 0] = 5
    s.status[np.arange(n) % 2 > 0, 1] = 5
    s.status[np.arange(n) % 2 > 0, 4] = 5
    s.status[5000:5200, [0, 1, 4]] = 6
    s.points[s.status[:, 0] != 0, :11] = (math.nan, math.nan, 0)
    s = s.without(np.flatnonzero(rng.random(n) < 0.02))
    path = changed(tmp_path, *((name, key, ms) for name in ("facing_target", "turning", "still")
                               for key, ms in (("on_after_ms", "30.0"), ("off_after_ms", "50.0"))))
    said = judge(tmp_path, s, path, every=(3, 2, 1, 1, 2))
    for name in NAMES:
        assert {state for state, _ in said[name]} == {OFF, ON, NM}, name
        assert {why for _, why in said[name]} >= {0, 1, 7, 10, 11}, name


def test_a_set_number_that_jumps_back_begins_again(tmp_path):
    s = script([head()] * 60)
    s.sets = np.concatenate([np.arange(100, 130), np.arange(5, 35)])
    said = judge(tmp_path, s)["still"]
    assert said[29] == (ON, 0) and said[30:50] == [(NM, 1)] * 20 and said[50] == (ON, 0)
    # Nor do the old ones come back where the new sets leave a number out.
    s = script([head(x=50.0)] * 30 + [head()] * 60)
    s.sets = np.concatenate([np.arange(100, 130), np.arange(80, 140)])
    said = judge(tmp_path, s.without(slice(50, 55)))["still"]
    assert said[50:71] == [(NM, 1)] * 20 + [(ON, 0)], "a gap, and never the heads 50 mm away"


def test_the_signals_get_the_head_that_the_fit_finds(tmp_path):
    """A head turned from ahead to 160 degrees left, drawn in the cameras, fitted, and named: facing, then not, then turned
    away while the fit has lost it."""
    turn = np.concatenate([np.zeros(40), np.arange(0, 160, 2.0), np.full(20, 160.0)])
    drawn = hr.draw(np.array([[0, 0, 0, t, 0, 0] for t in turn]))
    drawn = drawn.moved(np.random.default_rng(2).normal(0, 2, drawn.pixels.shape))
    s = Script([], hr.keypoints(drawn), drawn.status, np.arange(len(turn)))
    table = the_table()
    said = rp.cpp(tmp_path, SIGNALS, table, RATE, inputs_of(s),
                  more=[*hr.head_files(tmp_path), "--head", tmp_path / "found.bin"])
    found = np.frombuffer((tmp_path / "found.bin").read_bytes(), hr.FOUND)
    heads = [message.Head(*(int(f[k]) for k in ("state", "why", "flags", "cameras", "used", "left_out")),
                          *(tuple(f[k].tolist()) for k in ("mm", "mm_error", "mm_fit", "mm_noise", "deg", "deg_error", "deg_fit", "deg_noise"))) for f in found]
    rp.assert_same(said, rp.python(signalsref.load(SIGNALS, table), RATE, inputs_of(s), heads=heads, rig=RIG))
    state = {name: said.state[:, k] for k, name in enumerate(table.signals)}
    assert (state["facing_screen"][:40] == ON).all() and (state["still"][20:40] == ON).all()
    assert (state["facing_screen"][60:100] == OFF).all() and (state["turning"][65:100] == ON).all()
    assert found["state"][-1] == NM and state["turned_left"][-1] == ON and state["turned_right"][-1] == OFF


# ---- The page -------------------------------------------------------------------------------------------------------


def test_the_page_has_the_side_and_no_line(tmp_path):
    """A step of 50 ms has 5 sets. The side is that of the head
    the step shows, also of one not measured; the head's signals have no line."""
    heads = [head()] * 5 + [head(turn=80.0)] * 5 + [none()] * 60 + [head()] * 5 + [none()] * 5
    s = script(heads, seen=[0.0] * 5 + [80.0] * 5 + [120.0] * 60 + [0.0] * 5 + [None] * 5)
    path = tmp_path / "with_any.toml"
    path.write_text(SIGNALS.read_text() + ANY_TURNED)
    table = the_table(signalsref.signal_names(path))
    judge(tmp_path, s, path, steps_file=tmp_path / "steps.jsonl")
    got = [pagemsg.unpack(m) for m in (tmp_path / "steps.jsonl").read_bytes().splitlines()]
    assert got[0] == linesref.page_table(signalsref.load(path, table), table, rp.STEPS_RUN)
    assert {entry.line for entry in got[0].signals} == {"none"}
    assert [step.head.side for step in got[1:]] == [None] + ["left"] * 11 + [None] * 3
    assert [step.head.state for step in got[1:]] == [OFF] * 2 + [NM] * 12 + [OFF]
    assert {(row.value, row.threshold) for step in got[1:] for row in step.signals} == {(None, None)}
    assert _python_steps(table, path, s) == got[1:]


def test_the_page_is_told_the_first_still_signal_of_the_file(tmp_path):
    added = "".join(f"[signal.{name}]\n" + SIGNALS.read_text().split("[signal.still]\n")[1].split("[signal.")[0] for name in ("first", "second"))
    path = tmp_path / "two_more.toml"
    path.write_text(SIGNALS.read_text().replace("[signal.in_place]", added.replace("[signal.second]", "[signal.a_later]") + "[signal.in_place]")
                    .replace("[signal.still]", "[signal.sitting]"))
    table = the_table(signalsref.signal_names(path))
    judge(tmp_path, script([head()] * 20), path, steps_file=tmp_path / "steps.jsonl")
    told = pagemsg.unpack((tmp_path / "steps.jsonl").read_bytes().splitlines()[0])
    assert told.head_still == "sitting" and told == linesref.page_table(signalsref.load(path, table), table, rp.STEPS_RUN)


def test_with_both_sides_on_the_page_has_no_side(tmp_path):
    """The holds of two signals can overlap: turned to its right while the left one is still held on."""
    heads = [head(turn=80.0)] * 10 + [head(turn=-80.0)] * 20
    path = changed(tmp_path, ("turned_left", "off_after_ms", "100.0"))
    s = script(heads)
    said = judge(tmp_path, s, path, steps_file=tmp_path / "steps.jsonl")
    assert set(said["turned_left"][10:20]) == {(ON, 0)} == set(said["turned_right"][10:]), "both, for ten sets"
    got = [pagemsg.unpack(m) for m in (tmp_path / "steps.jsonl").read_bytes().splitlines()][1:]
    assert [step.head.side for step in got] == ["left", "left", None, None, "right"]
    assert _python_steps(the_table(), path, s) == got


def _python_steps(table, path, s) -> list:
    signal_set = signalsref.load(path, table)
    signals, lines = signalsref.Signals(signal_set, RATE, RIG), linesref.Lines(signal_set)
    steps, out = linesref.Steps(signal_set, 50_000_000, table.head), []
    page = linesref.page_table(signal_set, table, rp.STEPS_RUN)
    for i, number in enumerate(s.sets.tolist()):
        said = signals.step(number, s.points[i], s.status[i], s.heads[i], ())
        record = message.Record(number, number * 10_000_000 + 500_000, 0, 0, 0, 0, 0, 31, tuple(s.status[i]), (), (),
                                tuple(said), (), s.heads[i])
        done = steps.add(record, lines.step(s.points[i], s.status[i], ()))
        if done is not None:
            out.append(pagemsg.unpack(pagemsg.pack_step(rp.filled(done, page))))
    return out


# ---- Settings that are refused --------------------------------------------------------------------------------------


def test_every_setting_missing_is_refused_by_name(tmp_path):
    text, tried = SIGNALS.read_text(), 0
    text = "\n".join(line.split("  #")[0] for line in text.splitlines()) + "\n"
    for section, keys in _sections(text):
        for key in keys if section.startswith("signal.") else ():
            path = tmp_path / "signals.toml"
            path.write_text(_without(text, section, key))
            _refused_alike(tmp_path, path, the_table(), f"{section}.{key}")
            tried += 1
    assert tried == sum(len(signalsref.KEYS[k]) + 1 for k in ("facing", "facing", "head_still", "head_in", "head_turning",
                                                               "head_turning", "head_turning", "turned", "turned"))


@pytest.mark.parametrize("name, key, value", [
    ("facing_target", "area", "[[0.0, 0.0], [1.0, 1.0]]"), ("facing_target", "error_most", "0"),
    ("facing_target", "camera", '"face_left"'), ("still", "within_mm", "0"), ("still", "within_deg", "-1"),
    ("still", "for_ms", "0"), ("still", "for_ms", "60001"), ("still", "error_most", "true"),
    ("in_place", "box", "[[0.0, 0.0, 0.0]]"), ("in_place", "box", "[[0.0, 0.0, 0.0], [1.0, 0.0, 1.0]]"),
    ("in_place", "box", "[[0.0, 0.0], [1.0, 1.0]]"), ("turning", "faster_deg_s", "0"), ("turning", "window_ms", "60001"),
    ("turning", "way", '"left"'), ("turning", "way", "1"), ("turned_left", "side", '"any"'),
    ("turned_left", "from_deg", "0"), ("turned_left", "from_deg", "180.1"), ("turned_left", "last_ms", "0"),
])
def test_a_wrong_setting_is_refused_by_name(tmp_path, name, key, value):
    _refused_alike(tmp_path, changed(tmp_path, (name, key, value)), the_table(), f"signal.{name}.{key}")


def test_a_head_kind_needs_the_face_cameras(tmp_path):
    def with_roles(*roles):
        table = the_table(("s",))
        return replace(table, cameras=tuple(replace(c, role=r) for c, r in zip(table.cameras, roles)))

    for kind, roles, refused in (("facing", ("a", "b", "c", "d", "e"), True), ("facing", ("a", "b", "c", "d", "face_front"), False),
                                 ("turned", ("a", "face_right", "c", "d", "face_front"), True)):
        keys = {"facing": {"area": [[0, 0], [1, 0], [1, 1]]}, "turned": {"side": "left", "from_deg": 60, "last_ms": 100}}[kind]
        path = tmp_path / "signals.toml"
        path.write_text(rp.toml_text({k: v for k, v in rp.SOUND.items()},
                                     {"s": {"kind": kind, **keys, "error_most": 3, "on_after_ms": 0, "off_after_ms": 0}}))
        if refused:
            _refused_alike(tmp_path, path, with_roles(*roles), "signal.s.kind")
        else:
            signalsref.load(path, with_roles(*roles))


def _refused_at_open(tmp_path, path, table, rate, rig, named) -> None:
    more = hr.head_files(tmp_path) if rig.calibration else ()
    k = sum(len(c.keypoints) for c in table.cameras)
    empty = rp.Inputs(*(np.zeros(0, t) for t in (np.uint64, np.int64, np.int64)), np.zeros((0, 5), np.uint8),
                      np.zeros((0, k, 3), np.float32), np.zeros((0, len(table.sound)), np.float32))
    signal_set = signalsref.load(path, table)
    if named is None:
        signalsref.Signals(signal_set, rate, rig)
        rp.cpp(tmp_path, path, table, rate, empty, every=rig.every, more=more)
        return
    with pytest.raises(signalsref.SignalsError) as python:
        signalsref.Signals(signal_set, rate, rig)
    with pytest.raises(rp.Refused) as cpp:
        rp.cpp(tmp_path, path, table, rate, empty, every=rig.every, more=more)
    assert python.value.key == cpp.value.key == named


@pytest.mark.parametrize("name, key", [("still", "for_ms"), ("turning", "window_ms"), ("turned_left", "last_ms")])
def test_a_time_that_does_not_reach_the_last_picture_is_refused(tmp_path, name, key):
    """20 ms is 2 sets at 100/s: enough for a face camera on every second set, not when each is on every third."""
    path = changed(tmp_path, (name, key, "20.0"))
    for every, named in (((3, 2, 1, 1, 3), None), ((3, 3, 1, 1, 4), f"signal.{name}.{key}")):
        _refused_at_open(tmp_path, path, the_table(), RATE, replace(RIG, every=every), named)


def test_a_moving_window_that_does_not_reach_the_last_picture_is_refused(tmp_path):
    """The body camera's own rate counts, not the face's: 200 ms at 100/s are 20 sets."""
    table = message.unpack(rp.FIXTURES.joinpath("signals", "table.bin").read_bytes(), {}).table
    for every, named in (((1, 1, 20, 1, 1), None), ((21, 21, 1, 21, 21), None), ((1, 1, 21, 1, 1), "signal.moving.window_ms")):
        _refused_at_open(tmp_path, rp.SIGNALS, table, RATE, replace(rp.EACH_SET, every=every), named)


def test_another_calibration_or_shape_than_the_tables_is_refused(tmp_path):
    for key in ("calibration", "shape"):
        table = the_table()
        _refused_at_open(tmp_path, SIGNALS, replace(table, head=replace(table.head, **{key: "another@1"})), RATE, RIG, f"head.{key}")


def test_every_is_a_whole_number_from_one():
    for every in ((1, 1, 1, 1), (1, 1, 1, 1, 0), (1, 1, 1, 1, 1.5)):
        with pytest.raises(ValueError):
            signalsref.check_every(every)
