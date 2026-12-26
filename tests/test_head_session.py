"""A whole simulated session (the head tracking design's §9): boards drawn and calibrated, the head's shape learned from video with
that calibration, and `HeadFit` in C++ on heads all over the space. No step is given the truth; the tests are. One rig, a few seconds
a test: the sweep over many rigs, and what its numbers mean, is `tools/measure_head.py`'s (docs/measurements/simulation/).

The rules for the stated errors, 90 to 99 of 100, are from before any result: the noise's from the plan, the total error's from the
fix of XA-025. The other limits were chosen after trial runs of the sweep.

Without OpenCV these are skipped, and with `WLXS_REQUIRE_OPENCV=1` (CI) that fails.
"""

from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
import pytest

import head_replay as hr
import measure_head as mh
import test_calibrate as boards
from test_calibrate import cv2  # noqa: F401  (its fixture: OpenCV, or a skip that CI does not allow)
from wl_xspectator import calibrate
from wl_xspectator.calibration import file_text

SEED = 1


@pytest.fixture(scope="module")
def rig(cv2, tmp_path_factory):  # noqa: F811
    return mh.make_rig(tmp_path_factory.mktemp("rig"), SEED)


@pytest.fixture(scope="module")
def scanned(rig, tmp_path_factory):
    """The same calibration, with a shape from a scan, whose points are off by several times what noise does."""
    folder = tmp_path_factory.mktemp("scanned")
    (folder / "rig.calibration.json").write_text(file_text(rig.calibration))
    return mh.scan(folder, rig.calibration, SEED, hr.SETTINGS.point_px)


@pytest.fixture(scope="module")
def session(rig):
    """1000 heads over the whole space with the setting's noise, by each camera set."""
    heads, rng = hr.random_heads(1000, seed=71), np.random.default_rng(72)
    true = hr.draw(heads)
    seen = true.moved(mh.noise(rng, true.pixels.shape, rig.settings.point_px))
    return {slots: mh.compare(rig.fit(seen.only(slots)), rig.fit(true.only(slots)), heads) for slots in mh.CAMERAS}


@pytest.mark.parametrize("slots", mh.CAMERAS, ids=list(mh.CAMERAS.values()))
def test_the_stated_noise_holds(session, slots):
    """The stated noise is of the chance part: 90 to 99 of 100 heads lie within twice it of where the same calibration and shape put
    the head without noise, for each angle and direction."""
    off = session[slots]
    assert len(off.noise) > 400
    share = mh.within(off.chance, off.noise, 2)
    assert (share >= 0.90).all() and (share <= 0.99).all(), share
    assert (np.abs(off.chance) > 4 * off.noise).any(axis=1).mean() <= 0.005


@pytest.mark.parametrize("made_from", ["video", "scan"])
def test_the_total_errors_hold(cv2, tmp_path, made_from):  # noqa: F811
    """What a user of the message meets: the true head lies within twice the total error in 90 to 99 of 100 heads, for the place and for the
    angles, each over its three numbers, with all cameras, two and one. The offset is one a rig, so it takes many: 40, each with its
    own calibration, from boards held anew (their corners, without pictures), and its own shape, learned with that or marked on a scan."""
    board = replace(calibrate.load_board(boards.BOARD_FILE), least_cover=0.5)  # a few sessions fall short, and would be taken again
    offs = {slots: [] for slots in (hr.FACES, (mh.LEFT, mh.RIGHT), (mh.FRONT,))}
    for seed in range(200, 240):
        made = calibrate.solve(boards.sights(board, seed), board, boards.RIG, boards.MADE).calibration
        (tmp_path / "rig.calibration.json").write_text(file_text(made))
        if made_from == "scan":
            rig = mh.scan(tmp_path, made, seed, hr.SETTINGS.point_px)
        else:
            rig = mh.learn(tmp_path, made, seed, hr.SETTINGS.point_px, every=10)  # 30 sets of the film: quicker
        heads = hr.random_heads(100, seed)
        true = hr.draw(heads)
        seen = true.moved(mh.noise(np.random.default_rng(seed), true.pixels.shape, rig.settings.point_px))
        for slots, found in offs.items():
            found.append(mh.compare(rig.fit(seen.only(slots)), rig.fit(true.only(slots)), heads))
    for slots, found in offs.items():
        off = mh.joined(found)
        share = mh.within(off.total, off.error, 2)
        for part in (share[:3], share[3:]):
            assert 0.90 <= part.mean() <= 0.99, (slots, share)
        assert (off.noise <= off.error).all()
    alone = mh.within(mh.joined(offs[hr.FACES]).total, mh.joined(offs[hr.FACES]).noise, 2)
    assert alone[:3].max() < 0.5, "the noise alone does not say how far off the place is"


@pytest.mark.parametrize("which", ["rig", "scanned"])
def test_a_head_at_rest_is_never_said_to_move(request, which):
    """Also when the points' errors wander, and with the front camera in every second set: "still" is never off, "turning" never on.
    What cannot be told is not measured. With a scan's shape the head jumps a little when a camera comes or goes: other points, whose
    fixed errors are others. Over 20 rigs: `test_a_head_at_rest_is_not_off_when_the_front_camera_comes_and_goes`."""
    rig = request.getfixturevalue(which)
    for (wander_s, half), (off, states, _) in mh.at_rest(rig, 1, np.random.default_rng(73), (0.0, 1.0)).items():
        assert len(states) == 500 and len(off.noise) > 500, (wander_s, half)
        for name, said in zip(mh.SIGNALS, states.T):
            assert not (said == (0 if name.startswith("still") else 1)).any(), (name, wander_s, half)


@pytest.mark.parametrize("which", ["rig", "scanned"])
def test_a_head_that_turns_fast_is_said_to_turn(request, which):
    # The limit of 90 is held on this one rig. In the hardest setup, a scan's shape and the front camera in every second set, 2 of 20 trial rigs miss
    # it, the lowest with 84.8 (docs/measurements/simulation/2026-12-25-head.md); this rig does not. The rest is "not measured".
    rig = request.getfixturevalue(which)
    for states in mh.turning(rig, np.random.default_rng(74)):
        said = dict(zip(mh.SIGNALS, states.T))
        assert (said["turning, 50 deg/s over 0.2 s"] == 1).mean() > 0.9
        assert not (said[mh.LOOSE] == 1).any(), "it may be not measured, and is never still"


@pytest.mark.parametrize("which", ["rig", "scanned"])
def test_a_head_that_turns_far_enough_is_not_still(request, which):
    """The contract promises "off" only for a movement of more than `within` and 5 errors of a difference more. With the side cameras alone and a scan's
    shape that is 10 and 8 to 13 degrees, and at 100 degrees a second the head turns 20 in the window: "not measured" is then the right answer (the test
    above). So the turn here is worked out from the contract, by the largest fit error that the session itself states, and by
    `MARGIN` errors of a difference more, which are this test's: at just the promised movement the errors decide."""
    deg_s, said = mh.far_enough(request.getfixturevalue(which), 74)
    for states in said:
        assert len(states) > 500
        assert (states == 0).mean() > 0.9, deg_s


def test_no_turn_is_tried_where_the_signal_promises_nothing(monkeypatch):
    """A fit error stated far too large asks for an ever faster turn. Beyond the signal's own `error_most` that is refused, with the error."""
    def states(fit_deg):
        return lambda *_: [(np.zeros((1000, len(mh.SIGNALS))), np.full(6, fit_deg))] * 2
    monkeypatch.setattr(mh, "turning_session", states(mh.ERROR_MOST))
    assert mh.far_enough(None, 0)[0] == pytest.approx((10 + 6.2816 * math.sqrt(2) * 2) / 0.2)
    monkeypatch.setattr(mh, "turning_session", states(mh.ERROR_MOST + 0.1))
    with pytest.raises(ValueError, match="2.10 degrees, above the signal's error_most of 2"):
        mh.far_enough(None, 0)


def test_with_the_stereoscope_in_nothing_is_known(rig):
    wrong, asked = mh.stereoscope(rig, np.random.default_rng(75))
    assert (wrong, asked) == (0, 300 * (1 + len(mh.SIGNALS)))
