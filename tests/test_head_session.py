"""A whole simulated session (the head tracking design's §9): boards drawn and calibrated, the head's shape learned from video with
that calibration, and `HeadFit` in C++ on heads all over the space. No step is given the truth; the tests are. One rig, a few seconds
a test: the sweep over many rigs, and what its numbers mean, is `tools/measure_head.py`'s (docs/measurements/simulation/).

The rule for the claimed errors, 90 to 99 of 100, is the plan's, from before any result. The other limits were chosen after trial
runs of the sweep. The rule does not hold for the total error, and `test_the_claimed_error_is_not_the_total_error` says so.

Without OpenCV these are skipped, and with `WLXS_REQUIRE_OPENCV=1` (CI) that fails.
"""

from __future__ import annotations

import numpy as np
import pytest

import head_replay as hr
import measure_head as mh
from test_calibrate import cv2  # noqa: F401  (its fixture: OpenCV, or a skip that CI does not allow)

SEED = 1


@pytest.fixture(scope="module")
def rig(cv2, tmp_path_factory):  # noqa: F811
    return mh.make_rig(tmp_path_factory.mktemp("rig"), SEED)


@pytest.fixture(scope="module")
def session(rig):
    """1000 heads over the whole space with the setting's noise, by each camera set."""
    heads, rng = hr.random_heads(1000, seed=71), np.random.default_rng(72)
    true = hr.draw(heads)
    seen = true.moved(mh.noise(rng, true.pixels.shape, rig.settings.point_px))
    return {slots: mh.compare(rig.fit(seen.only(slots)), rig.fit(true.only(slots)), heads) for slots in mh.CAMERAS}


@pytest.mark.parametrize("slots", mh.CAMERAS, ids=list(mh.CAMERAS.values()))
def test_the_claimed_errors_hold(session, slots):
    """The claimed error is of the chance part: 90 to 99 of 100 heads lie within twice it of where the same calibration and shape put
    the head without noise, for each angle and direction."""
    off = session[slots]
    assert len(off.claimed) > 400
    share = mh.within(off.chance, off.claimed, 2)
    assert (share >= 0.90).all() and (share <= 0.99).all(), share
    assert (np.abs(off.chance) > 4 * off.claimed).any(axis=1).mean() <= 0.005


def test_the_fixed_offset_is_within_what_the_calibration_and_the_shape_say(rig):
    """Straight ahead at the usual place, without noise: what stays is the zero's error and the calibration's direction. The place has
    no stated error; the board's file says 1 mm a mark, four of them."""
    straight = np.zeros((1, 6))
    found = rig.fit(hr.draw(straight))
    fixed = mh.compare(found, found, straight).fixed[0]
    stated = np.sqrt(rig.zero_deg**2 + rig.direction_deg**2)
    assert (np.abs(fixed[3:]) < 3 * stated).all(), (fixed, stated)
    assert (np.abs(fixed[:3]) < 3 * 1.0 / np.sqrt(4)).all(), fixed


def test_the_claimed_error_is_not_the_total_error(rig, session):
    """WHAT IS TRUE, NOT WHAT IS WANTED. The message's errors leave out the calibration and the shape's zero, as `head-fit.md` says.
    With all three cameras the chance error is so small that the fixed offset is most of the total: far fewer than 90 of 100 heads
    lie within twice the claimed error of the true place. When this fails because the message says more, change the contract with it."""
    off = session[hr.FACES]
    assert mh.within(off.total, off.claimed, 2)[:3].min() < 0.5
    all_of_it = np.sqrt(off.claimed[:, 3:] ** 2 + rig.zero_deg**2 + rig.direction_deg**2)
    assert (mh.within(off.total[:, 3:], all_of_it, 3) >= 0.9).all(), "the angles' stated errors, taken together, do hold it"


def test_a_head_at_rest_is_never_said_to_move(rig):
    """Also when the points' errors wander, and with the front camera in every second set: "still" is never off, "turning" never on.
    What cannot be told is not measured."""
    for (wander_s, half), (off, states, _) in mh.at_rest(rig, 1, np.random.default_rng(73), (0.0, 1.0)).items():
        assert len(states) == 500 and len(off.claimed) > 500, (wander_s, half)
        for name, said in zip(mh.SIGNALS, states.T):
            assert not (said == (0 if name.startswith("still") else 1)).any(), (name, wander_s, half)


def test_a_head_that_turns_fast_is_said_to_turn(rig):
    for states in mh.turning(rig, np.random.default_rng(74)):
        said = dict(zip(mh.SIGNALS, states.T))
        assert (said["turning, 50 deg/s over 0.2 s"] == 1).mean() > 0.9
        assert (said["still, 10 mm and 10 deg over 0.2 s"] == 0).mean() > 0.9


def test_with_the_stereoscope_in_nothing_is_known(rig):
    wrong, asked = mh.stereoscope(rig, np.random.default_rng(75))
    assert (wrong, asked) == (0, 300 * (1 + len(mh.SIGNALS)))
