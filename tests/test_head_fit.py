"""The head fit (`docs/contracts/head-fit.md`): C++'s `HeadFit`, through `xspectator_replay --head`, against heads placed by the
test, against the reference (`wl_xspectator/headref.py`), and against what the design says a sign is. A believable wrong head is
worse than none, so most of these look for one."""

from __future__ import annotations

import dataclasses
import math

import numpy as np
import pytest

import head_replay as hr
import signals_replay as rp
import test_calibration as tc
import test_head_shape as films
from head_replay import ALL_SETS, FACES, FRONT, HEAD, LEFT, RIGHT, SETTINGS
from wl_xspectator import calibrate, headref, headshape, message, signalsref
from wl_xspectator.message import State, Status, Why

NAMES = HEAD.shape.names
ERROR_MM = np.array([p.error_mm for p in HEAD.shape.points])
PAIRS = [(NAMES.index(f"{part}_l"), NAMES.index(f"{part}_r")) for part in ("eye_in", "eye_out", "brow", "ear")]


def noisy(heads: np.ndarray, seed: int, px: float = SETTINGS.point_px) -> hr.Drawn:
    """What the cameras see when the settings and the shape file say how wrong they are: each head's true shape is off the
    file's by its `error_mm`, and each point is placed with an error of `px`."""
    rng = np.random.default_rng(seed)
    drawn = hr.draw(heads, shape_off=rng.normal(size=(len(heads), len(NAMES), 3)) * ERROR_MM[:, None])
    return drawn.moved(rng.normal(0, px, drawn.pixels.shape))


def swapped(drawn: hr.Drawn, slots, pairs) -> hr.Drawn:
    """Left and right taken for each other in these cameras: the two points' pixels and whether each is seen."""
    pixels, seen = drawn.pixels.copy(), drawn.seen.copy()
    for slot in slots:
        for a, b in pairs:
            pixels[:, slot, [a, b]], seen[:, slot, [a, b]] = pixels[:, slot, [b, a]], seen[:, slot, [b, a]]
    return dataclasses.replace(drawn, pixels=pixels, seen=seen)


def fit(folder, drawn: hr.Drawn, settings=SETTINGS, **more) -> np.ndarray:
    return hr.cpp(folder, hr.keypoints(drawn), drawn.status, settings, **more)


def reference(settings=SETTINGS) -> headref.HeadFit:
    return headref.HeadFit(tc.example(), HEAD.shape, settings, hr.table())


def sure(folder) -> dict:
    """The fixture's calibration and shape, both stating next to no error of the frame and of the zero, as is true of them here: what is
    left in the total error is the noise and the shape's points."""
    calibration = dataclasses.replace(tc.example(), place_error_mm=(1e-6,) * 3, direction_error_deg=(1e-6,) * 3)
    shape = dataclasses.replace(HEAD.shape, zero_error_deg=(1e-6,) * 3, zero_error_mm=1e-6)
    (folder / "sure.json").write_text(headshape.file_text(shape))
    return dict(the_table=hr.table(calibration, shape), calibration=tc.written(folder, calibration), shape=folder / "sure.json")


def errors_off(found: np.ndarray, heads: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Which heads were measured, and how far each of their six numbers is from the truth, in the total error it claims (found with `sure`):
    each of `noisy`'s heads has a shape error of its own, so this is over many shapes."""
    ok = found["state"] == State.OFF
    mm, deg = hr.off(found[ok], heads[ok])
    return ok, np.concatenate([np.abs(mm) / found["mm_error"][ok], np.abs(deg) / found["deg_error"][ok]], axis=1)


def assert_none(found: np.ndarray, why: int = Why.LIKELIHOOD) -> None:
    """Not measured, for `why`, with no number, no camera and no count."""
    assert (found["state"] == State.NOT_MEASURED).all() and (found["why"] == why).all()
    for key in ("mm", "mm_error", "mm_fit", "mm_noise", "deg", "deg_error", "deg_fit", "deg_noise"):
        assert np.isnan(found[key]).all()
    for key in ("cameras", "used", "left_out"):
        assert (found[key] == 0).all()


# ---- The signs, by hand ---------------------------------------------------------------------------------------------


def seen_by_a_plain_front_camera(place) -> np.ndarray:
    """The pixels of the shape's points, each moved by `place(x, y, z)`, in the plain level front camera of
    `test_calibration.with_front`: worked out by hand, 1000 px over the depth, the animal's left on the picture's right."""
    out = []
    for p in HEAD.shape.points:
        x, y, z = place(*p.mm)
        out.append((500 + 1000 * x / (600 - z), 400 - 1000 * y / (600 - z)))
    return np.array(out)


C, S = math.cos(math.radians(20)), math.sin(math.radians(20))


@pytest.mark.parametrize("number, place, nose_or_crown, axis, sign", [
    (3, lambda x, y, z: (C * x + S * z, y, C * z - S * x), "nose", 0, 1),  # turned to its left: what is ahead goes to +x
    (4, lambda x, y, z: (x, C * y + S * z, C * z - S * y), "nose", 1, -1),  # nodded up: what is ahead goes up
    (5, lambda x, y, z: (C * x - S * y, C * y + S * x, z), "crown", 0, -1),  # toward its right shoulder: the top goes to -x
], ids=["turn", "nod", "tilt"])
def test_each_angle_has_the_sign_the_design_says(tmp_path, number, place, nose_or_crown, axis, sign):
    calibration = tc.with_front()
    at, straight = seen_by_a_plain_front_camera(place), seen_by_a_plain_front_camera(lambda x, y, z: (x, y, z))
    k = NAMES.index(nose_or_crown)
    assert (at[k] - straight[k])[axis] * sign > 10, "in the picture, as a person would see it"
    drawn = hr.draw(np.zeros((1, 6)))
    pixels, seen = np.zeros_like(drawn.pixels), np.zeros_like(drawn.seen)
    pixels[0, FRONT], seen[0, FRONT] = at, True
    drawn = dataclasses.replace(drawn, pixels=pixels, seen=seen).only((FRONT,))
    want = np.zeros(6)
    want[number] = 20
    found = fit(tmp_path, drawn, the_table=hr.table(calibration), calibration=tc.written(tmp_path, calibration))
    assert found["state"][0] == State.OFF and found["cameras"][0] == 1 << FRONT
    assert np.concatenate([found["mm"][0], found["deg"][0]]) == pytest.approx(want, abs=0.01)
    judged = headref.HeadFit(calibration, HEAD.shape, SETTINGS, hr.table(calibration)).fit(hr.keypoints(drawn)[0], drawn.status[0])
    assert (*judged.mm, *judged.deg) == pytest.approx(want, abs=0.01)


# ---- Without noise --------------------------------------------------------------------------------------------------


def exact_shape(folder):
    """The fixture's head with next to no error in its file: then only a head that is right explains the points."""
    shape = dataclasses.replace(HEAD.shape, points=tuple(dataclasses.replace(p, error_mm=0.001) for p in HEAD.shape.points))
    path = folder / "exact.json"
    path.write_text(headshape.file_text(shape))
    return path


@pytest.mark.parametrize("slots", ALL_SETS, ids=lambda s: "".join(map(str, s)))
def test_without_noise_the_head_is_found_wherever_enough_points_are_seen(tmp_path, slots):
    """Within 0.01 mm and 0.01 degree, over turns of 120, nods of 40 and tilts of 30 degrees either way; never one with fewer
    points. The heads are at random, so each starts from one that has nothing to do with it; in another order, the same."""
    heads = hr.random_heads(600, seed=21)
    drawn = hr.draw(heads).only(slots)
    settings = dataclasses.replace(SETTINGS, point_px=0.01)
    more = dict(shape=exact_shape(tmp_path))
    found = fit(tmp_path, drawn, settings, **more)
    enough = (drawn.seen & (drawn.status == 0)[..., None]).any(axis=1).sum(axis=1) >= settings.points_least
    assert 300 < enough.sum() and (len(slots) > 1 or enough.sum() < 600)
    assert_none(found[~enough])
    assert (found["state"][enough] == State.OFF).all()
    mm, deg = hr.off(found[enough], heads[enough])
    assert np.abs(mm).max() < 0.01 and np.abs(deg).max() < 0.01
    assert (found["left_out"] == 0).all()
    assert (found["cameras"] & (0xFF - sum(1 << k for k in slots)) == 0).all()

    order = np.random.default_rng(5).permutation(len(heads))
    again = fit(tmp_path, hr.Drawn(drawn.pixels[order], drawn.seen[order], drawn.status[order]), settings, **more)
    assert (again["state"] == found["state"][order]).all()
    mm, deg = hr.off(again[enough[order]], heads[order][enough[order]])
    assert np.abs(mm).max() < 0.01 and np.abs(deg).max() < 0.01


# ---- Against the reference ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("slots", ALL_SETS, ids=lambda s: "".join(map(str, s)))
def test_with_noise_the_reference_says_the_same(tmp_path, slots):
    """Set by set: the same state, reason, cameras and counts, and the numbers within a tenth of the claimed error. A third
    of the sets as they are, a third with points missing at random, a third with a pair swapped in one camera. (The reference looks
    from more starts. In about 1 of 1000 sets with a swapped pair it finds a second head that C++ does not, and says not
    measured where C++ sends one; none of these is among them.)"""
    heads = hr.random_heads(18, seed=31 + sum(slots))
    drawn, rng = noisy(heads, seed=32), np.random.default_rng(33)
    drawn.seen[6:12] &= rng.random(drawn.seen[6:12].shape) < 0.8
    wrong = swapped(drawn, slots[:1], PAIRS[1:2])
    drawn.pixels[12:], drawn.seen[12:] = wrong.pixels[12:], wrong.seen[12:]
    drawn = drawn.only(slots)
    found, judge, points = fit(tmp_path, drawn), reference(), hr.keypoints(drawn)
    measured = 0
    for i, cpp in enumerate(found):
        said = judge.fit(points[i], drawn.status[i])
        assert (said.state, said.why, said.cameras, said.used, said.left_out) == tuple(
            int(cpp[k]) for k in ("state", "why", "cameras", "used", "left_out")), f"set {i}"
        if said.state != State.OFF:
            continue
        measured += 1
        assert np.abs(cpp["mm"] - said.mm) == pytest.approx(np.zeros(3), abs=0.1 * min(said.mm_noise))
        assert np.abs((cpp["deg"] - said.deg + 180) % 360 - 180) == pytest.approx(np.zeros(3), abs=0.1 * min(said.deg_noise))
        assert (*cpp["mm_noise"], *cpp["deg_noise"]) == pytest.approx((*said.mm_noise, *said.deg_noise), rel=0.01)
        assert (*cpp["mm_fit"], *cpp["deg_fit"]) == pytest.approx((*said.mm_fit, *said.deg_fit), rel=0.01)
        assert (*cpp["mm_error"], *cpp["deg_error"]) == pytest.approx((*said.mm_error, *said.deg_error), rel=0.01)
    assert measured >= 5


# ---- Heads that cannot be told --------------------------------------------------------------------------------------


def test_two_poses_that_fit_alike_are_not_measured(tmp_path):
    """The inner eye corners and the brows are nearly flat. Seen by one camera alone they fit two heads, and nothing says
    which is true: C++ and the reference both say so, wherever the head was before. With a second camera they are enough."""
    four = [NAMES.index(n) for n in ("eye_in_l", "eye_in_r", "brow_l", "brow_r")]
    settings = dataclasses.replace(SETTINGS, points_least=4)
    turns = np.array([-30, -15, 0, 15, 30, 40], float)
    heads = np.array([[0, 0, 0, turn, nod, 0] for turn in turns for nod in (-15, 0, 15)], float)
    drawn = hr.draw(heads)
    drawn.seen[:, :, [k for k in range(len(NAMES)) if k not in four]] = False
    alone = drawn.only((FRONT,))
    assert (alone.seen[:, FRONT].sum(axis=1) == 4).all()
    assert_none(fit(tmp_path, alone, settings))
    judge = reference(settings)
    for points, status in zip(hr.keypoints(alone)[::4], alone.status[::4]):
        said = judge.fit(points, status)
        assert (said.state, said.why) == (State.NOT_MEASURED, Why.LIKELIHOOD)

    # After the true head itself, seen by all: the head before never decides.
    after = hr.Drawn(*(np.repeat(v, 2, axis=0) for v in (drawn.pixels, hr.draw(heads).seen, drawn.status)))
    after.seen[1::2], after.status[1::2] = alone.seen, alone.status
    found = fit(tmp_path, after, settings)
    assert (found["state"][::2] == State.OFF).all()
    assert_none(found[1::2])


def test_a_point_swapped_left_for_right_is_left_out_and_counted(tmp_path):
    """One eye corner found at the other's place in the front camera's picture, and a whole pair swapped there."""
    heads = hr.random_heads(300, seed=41, sideways=20) * [1, 1, 1, 0.25, 0.5, 0.5]  # turned by 30 at most: all three see both
    drawn = noisy(heads, seed=42)
    a, b = PAIRS[1]
    drawn = hr.Drawn(*(v[drawn.seen[:, FRONT][:, [a, b]].all(axis=1)] for v in (drawn.pixels, drawn.seen, drawn.status)))
    clean = fit(tmp_path, drawn, **sure(tmp_path))
    one = dataclasses.replace(drawn, pixels=drawn.pixels.copy())
    one.pixels[:, FRONT, a] = drawn.pixels[:, FRONT, b]
    for wrong, count in ((one, 1), (swapped(drawn, (FRONT,), PAIRS[1:2]), 2)):
        found = fit(tmp_path, wrong)
        both = (found["state"] == State.OFF) & (clean["state"] == State.OFF)
        assert both.mean() > 0.9
        assert (found["left_out"][both] - clean["left_out"][both] == count).mean() > 0.98
        pulled = np.abs(found["deg"] - clean["deg"])[both] / clean["deg_error"][both]
        assert pulled.max() < 2, "without the point, not pulled by it"


def test_with_half_of_the_points_swapped_there_is_no_head(tmp_path):
    """Two of the pairs in every camera: about half of the points. Not measured, but for the few that turn so that the two of a
    pair lie nearly on each other; and no such head is wrong by more than 4 of its errors."""
    heads = hr.random_heads(400, seed=43, sideways=20) * [1, 1, 1, 0.25, 0.5, 0.5]
    found = fit(tmp_path, swapped(noisy(heads, seed=44), FACES, PAIRS[1:]))
    assert_none(found)


def test_a_face_seen_from_behind_is_no_head(tmp_path):
    """All of left and right swapped in one camera's picture fit a head that shows it its back. Without the check for it, 100,
    111 and 157 of the 300 are measured (counted with the reference), and wrong by up to 180 degrees."""
    heads = hr.random_heads(300, seed=45)
    for slot in FACES:
        drawn = swapped(noisy(heads, seed=46), (slot,), PAIRS).only((slot,))
        assert_none(fit(tmp_path, drawn))


@pytest.mark.parametrize("slot", FACES)
def test_the_reference_finds_no_head_seen_from_behind_either(tmp_path, monkeypatch, slot):
    """The first 12 of the same drawings, set by set as the C++ says. At least 3 of them are refused by this check
    alone: without it the reference measures them."""
    drawn = swapped(noisy(hr.random_heads(300, seed=45), seed=46), (slot,), PAIRS).only((slot,))
    drawn = dataclasses.replace(drawn, pixels=drawn.pixels[:12], seen=drawn.seen[:12], status=drawn.status[:12])
    judge, points = reference(), hr.keypoints(drawn)

    def said() -> list[tuple]:
        return [(h.state, h.why, h.cameras, h.used, h.left_out) for h in (judge.fit(p, s) for p, s in zip(points, drawn.status))]
    found = fit(tmp_path, drawn)
    assert_none(found)
    assert said() == [tuple(int(cpp[k]) for k in ("state", "why", "cameras", "used", "left_out")) for cpp in found]
    monkeypatch.setattr(judge, "_from_behind", lambda *_: False)
    measured = sum(state == State.OFF for state, *_ in said())
    assert measured >= 3, "another rule refuses these, so they do not test this one"


def test_beyond_a_nod_of_75_degrees_there_is_no_head(tmp_path):
    """There turn and tilt become one movement. Up to it, the claimed errors hold, and the turn's grows."""
    count = 400
    rng = np.random.default_rng(47)
    heads = np.column_stack([rng.uniform(-20, 20, (count, 3)), rng.uniform(-30, 30, count),
                             rng.uniform(60, 90, count) * rng.choice([-1, 1], count), rng.uniform(-30, 30, count)])
    found = fit(tmp_path, noisy(heads, seed=48), **sure(tmp_path))
    ok, z = errors_off(found, heads)
    assert ok.sum() > 50 and (np.abs(found["deg"][ok, 1]) <= 75).all()
    assert not ok[np.abs(heads[:, 4]) > 82].any()
    assert (z > 4).any(axis=1).mean() < 0.02
    assert np.median(found["deg_error"][ok, 0]) > 1.5 * np.median(found["deg_error"][ok, 1])


# ---- The claimed errors ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize("slots", ALL_SETS, ids=lambda s: "".join(map(str, s)))
def test_the_claimed_errors_hold(tmp_path, slots):
    """Over the whole range: 93 to 99 of 100 within twice the claimed error, for each of the six numbers, and at most 3 in 1000
    heads with any number more than 4 errors off. With three cameras this fails when a point's shape error is counted as a new
    one in each camera."""
    heads = hr.random_heads(2000, seed=51)
    ok, z = errors_off(fit(tmp_path, noisy(heads, seed=52).only(slots), **sure(tmp_path)), heads)
    assert ok.sum() > 900
    within = (z < 2).mean(axis=0)
    assert (within > 0.93).all() and (within < 0.99).all(), within
    assert (z > 4).any(axis=1).mean() <= 0.003


def test_the_fits_error_leaves_out_what_the_calibration_and_the_zero_are_off_by(tmp_path):
    """Those are in every head alike, whatever points it rests on. The same points, with and without them: the fit's error is the same, and
    without them it is the total."""
    drawn = noisy(hr.random_heads(300, seed=57), seed=58)
    stated, without = fit(tmp_path, drawn), fit(tmp_path, drawn, **sure(tmp_path))
    ok = stated["state"] == State.OFF
    assert ok.sum() > 200
    for of in ("mm", "deg"):
        assert without[f"{of}_fit"][ok] == pytest.approx(stated[f"{of}_fit"][ok], rel=1e-4)
        assert without[f"{of}_error"][ok] == pytest.approx(without[f"{of}_fit"][ok], rel=0.01)
        assert (stated[f"{of}_error"][ok] > stated[f"{of}_fit"][ok]).all() and (stated[f"{of}_fit"][ok] > stated[f"{of}_noise"][ok]).all()


@pytest.mark.parametrize("slots", [(FRONT,), (LEFT, RIGHT), FACES], ids=lambda s: "".join(map(str, s)))
@pytest.mark.parametrize("made_from", ["scan", "video"])
def test_the_noise_is_what_is_new_in_each_set(tmp_path, made_from, slots):
    """One head and one shape file, off by the same in every set, as a file is. Held still at each of five poses for 1000 sets: 90 to 99 of 100
    lie within twice the stated noise of their own mean, for each of the six numbers. (The rule was set before any result.) A noise
    that holds the shape's errors too is several times too large for a scan's shape."""
    poses = np.array([[0, 0, 0, 0, 0, 0], [10, -5, 5, 25, 10, 5], [-20, 10, 0, -25, -15, 10], [5, 20, -10, 10, 20, -15], [0, -30, 20, -10, 0, 0]], float)
    heads, rng = np.repeat(poses, 1000, axis=0), np.random.default_rng(56)
    if made_from == "scan":  # the file is the fixture's, and the true head is off it by what the file says
        path, shape, off = hr.FOLDER / "shape.json", HEAD.shape, rng.normal(size=(len(NAMES), 3)) * ERROR_MM[:, None]
    else:  # the head is the fixture's, and the file is what a film of it gave
        sets, zero = films.film(seed=5, noise_px=SETTINGS.point_px)
        shape = headshape.from_video(sets, tc.example(), zero, name="filmed", version=1).shape
        path, off = tmp_path / "filmed.json", None
        path.write_text(headshape.file_text(dataclasses.replace(shape, accepted_by_person=True)))
    drawn = hr.draw(heads, shape_off=off)
    drawn = drawn.moved(rng.normal(0, SETTINGS.point_px, drawn.pixels.shape)).only(slots)
    found = fit(tmp_path, drawn, the_table=hr.table(shape=shape, names=NAMES), shape=path)
    assert (found["state"] == State.OFF).mean() > 0.95
    six, noise = (np.concatenate([found[mm], found[deg]], axis=1).astype(float).reshape(len(poses), -1, 6)
                  for mm, deg in (("mm", "deg"), ("mm_noise", "deg_noise")))
    near = np.where(np.isnan(six), np.nan, np.abs(six - np.nanmean(six, axis=1, keepdims=True)) <= 2 * noise)
    within = np.nanmean(near, axis=(0, 1))
    assert (within >= 0.90).all() and (within <= 0.99).all(), within


@pytest.mark.parametrize("slots", [(LEFT,), (FRONT,), FACES], ids=lambda s: "".join(map(str, s)))
def test_the_total_errors_hold_the_fixed_offsets(tmp_path, slots):
    """Each head seen in a rig whose frame is off by a turn and a shift, with a shape whose zero and origin are off, all drawn from what the two
    files state: 93 to 99 of 100 heads lie within twice the total error of the true one, over the whole range, for each of the six
    numbers. What is stated is large here, and different about each axis, so that one taken for another fails."""
    calibration = dataclasses.replace(tc.example(), place_error_mm=(0.2, 1.0, 3.0), direction_error_deg=(2.0, 0.3, 0.8))
    shape = dataclasses.replace(HEAD.shape, zero_error_deg=(3.0, 0.3, 1.0), zero_error_mm=2.0)
    (tmp_path / "shape.json").write_text(headshape.file_text(shape))
    drawn, rng = hr.random_heads(2000, seed=53), np.random.default_rng(54)
    found = fit(tmp_path, noisy(drawn, seed=55).only(slots), the_table=hr.table(calibration, shape),
                calibration=tc.written(tmp_path, calibration), shape=tmp_path / "shape.json")
    heads = np.empty_like(drawn)
    for i, one in enumerate(drawn):  # where the head truly is, when the wrong frame and the wrong zero say `one`
        frame = calibrate._turn(np.radians(rng.normal(0, calibration.direction_error_deg)))
        R = headshape.rotation(*one[3:])
        at = one[:3] + rng.normal(0, calibration.place_error_mm) + R @ rng.normal(0, shape.zero_error_mm, 3)
        heads[i, :3] = frame @ at
        heads[i, 3:] = headref.angles(frame @ R @ headshape.rotation(*rng.normal(0, shape.zero_error_deg)))
    ok = found["state"] == State.OFF
    mm, deg = hr.off(found[ok], heads[ok])
    within = np.concatenate([np.abs(mm) < 2 * found["mm_error"][ok], np.abs(deg) < 2 * found["deg_error"][ok]], axis=1).mean(axis=0)
    assert ok.sum() > 900 and (within > 0.93).all() and (within < 0.99).all(), within



@pytest.mark.parametrize("what", ["missing", "swapped in one camera", "one point off", "all swapped in one camera"])
def test_points_that_are_missing_or_wrong_seldom_give_a_wrong_head(tmp_path, what):
    """Of all heads sent as measured, over every camera set, few lie more than 4 of their errors from the truth: at most 5 in 1000,
    and 10 in 1000 when all of one camera's points are swapped, where its face fits a head that looks another way."""
    heads, rng = hr.random_heads(500, seed=61), np.random.default_rng(62)
    drawn = noisy(heads, seed=63)
    if what == "missing":
        drawn.seen &= rng.random(drawn.seen.shape) < rng.uniform(0.3, 1, (len(heads), 1, 1))
    elif what == "one point off":
        for i in range(len(heads)):
            seen = np.argwhere(drawn.seen[i])
            drawn.pixels[(i, *seen[rng.integers(len(seen))])] += rng.normal(0, 60, 2)
    else:
        parts = [hr.Drawn(drawn.pixels[k::12], drawn.seen[k::12], drawn.status[k::12]) for k in range(12)]
        parts = [swapped(part, (FACES[k % 3],), PAIRS if what.startswith("all") else [PAIRS[k // 3]])
                 for k, part in enumerate(parts)]
        for k, part in enumerate(parts):
            drawn.pixels[k::12], drawn.seen[k::12] = part.pixels, part.seen
    sent = wrong = 0
    for slots in ALL_SETS:
        ok, z = errors_off(fit(tmp_path, drawn.only(slots), **sure(tmp_path)), heads)
        sent, wrong = sent + ok.sum(), wrong + (z > 4).any(axis=1).sum()
    assert sent > 900
    assert wrong <= (0.01 if what.startswith("all") else 0.005) * sent, f"{wrong} of {sent}"


# ---- Reasons --------------------------------------------------------------------------------------------------------

M, N, L, W, O, D, B = (Status.MEASURED, Status.NO_FRAME, Status.CAMERA_LOST, Status.LAMP_WRONG, Status.NO_MODEL,
                       Status.NOT_DUE, Status.BLOCKED)


@pytest.mark.parametrize("left, right, front, why", [
    (M, M, M, 0), (M, L, B, 0), (B, B, M, 0), (M, D, D, 0),
    (L, L, L, Why.CAMERA), (N, B, B, Why.CAMERA), (B, B, B, Why.BLOCKED), (W, B, B, Why.LAMP), (O, W, B, Why.LAMP),
    (O, O, B, Why.MODEL), (D, D, B, Why.BLOCKED), (D, W, O, Why.LAMP), (D, D, D, Why.CAMERA),
])
def test_the_reason_a_head_is_not_measured(tmp_path, left, right, front, why):
    """With no face camera measured, the lowest reason among them. A head is measured in the set before, which must leave no
    trace. The body cameras are measured throughout, and do not count."""
    drawn = hr.draw(np.zeros((3, 6)))
    drawn.status[:, 2:4] = M
    drawn.status[1, list(FACES)] = left, right, front
    found = fit(tmp_path, drawn)
    assert (found["state"][[0, 2]] == State.OFF).all()
    if why:
        assert_none(found[1:2], why)
    else:
        assert found["state"][1] == State.OFF
        assert found["cameras"][1] == sum(1 << k for k, s in zip(FACES, (left, right, front)) if s == M)
    said = reference().fit(hr.keypoints(drawn)[1], drawn.status[1])
    assert (said.why, said.cameras) == (why, found["cameras"][1])


def test_too_few_points_are_no_head(tmp_path):
    """Six different points are asked for. Five in all three cameras are still five; a likelihood at the floor counts as seen,
    one below it, or a place that is no number, does not."""
    drawn = hr.draw(np.zeros((5, 6)))
    six = np.array([n in ("eye_in_l", "eye_in_r", "bridge", "nose", "brow_l", "brow_r") for n in NAMES])
    assert drawn.seen[:, FACES][:, :, six].all()
    likelihood = np.where(six, 0.5, 0.05) * np.ones(drawn.seen.shape)
    likelihood[1, :, NAMES.index("nose")] = np.nextafter(np.float32(0.5), np.float32(0))
    likelihood[3, :, NAMES.index("nose")] = math.nan
    points = hr.keypoints(drawn, likelihood)
    points[2].reshape(3, len(NAMES), 3)[:, NAMES.index("nose"), 0] = math.nan
    found = hr.cpp(tmp_path, points, drawn.status)
    assert (found["state"][[0, 4]] == State.OFF).all() and (found["used"][[0, 4]] == 18).all()
    assert_none(found[1:4])
    judge = reference()
    assert [judge.fit(p, s).why for p, s in zip(points, drawn.status)] == [0, 7, 7, 7, 0]


def test_without_a_calibration_a_shape_or_settings_there_is_no_head(tmp_path):
    """No calibration first (5), then no shape or no `[head]` (6), before anything else: also when every camera is lost."""
    drawn = hr.draw(np.zeros((2, 6)))
    drawn.status[1] = L
    points, whole = hr.keypoints(drawn), hr.table()
    for calibration, shape, settings, why in ((False, True, True, 5), (False, False, False, 5), (True, False, True, 6),
                                              (True, True, False, 6)):
        entry = message.HeadEntry(whole.head.shape if shape else "", whole.head.calibration if calibration else "")
        table = dataclasses.replace(whole, head=entry)
        found = hr.cpp(tmp_path, points, drawn.status, SETTINGS if settings else None, table,
                       tc.EXAMPLE if calibration else None, hr.FOLDER / "shape.json" if shape else None)
        assert_none(found, why)
        judge = headref.HeadFit(tc.example() if calibration else None, HEAD.shape if shape else None,
                                SETTINGS if settings else None, table)
        assert [judge.fit(p, s).why for p, s in zip(points, drawn.status)] == [why, why]


def test_a_shape_from_video_is_called_provisional(tmp_path):
    shape = dataclasses.replace(HEAD.shape, made_from="video")
    path = tmp_path / "video.json"
    path.write_text(headshape.file_text(shape))
    drawn = hr.draw(np.zeros((2, 6)))
    drawn.status[1] = L
    assert list(fit(tmp_path, drawn, shape=path)["flags"]) == [1, 1]
    assert list(fit(tmp_path, drawn)["flags"]) == [0, 0]
    judge = headref.HeadFit(tc.example(), shape, SETTINGS, hr.table())
    assert [judge.fit(p, s).flags for p, s in zip(hr.keypoints(drawn), drawn.status)] == [1, 1]


# ---- At open --------------------------------------------------------------------------------------------------------


def refused(folder, table=None, settings=SETTINGS, text=None, shape=HEAD.shape) -> tuple[str, str]:
    """The key C++ and the reference refuse by: the same one. And C++'s words."""
    table = table or hr.table()
    drawn = hr.draw(np.zeros((1, 6)))
    points = np.zeros((1, sum(len(c.keypoints) for c in table.cameras), 3), np.float32)
    with pytest.raises(rp.Refused) as cpp:
        hr.cpp(folder, points, drawn.status, settings, table, text=text)
    path = folder / "signals.toml"
    with pytest.raises((signalsref.SignalsError, headref.HeadFitError)) as python:
        headref.HeadFit(tc.example(), shape, signalsref.load(path, table).head, table)
    assert cpp.value.key == python.value.key
    return cpp.value.key, str(cpp.value)


def test_every_setting_is_refused_by_name(tmp_path):
    lines = {key: f"{key} = {getattr(SETTINGS, key)!r}\n" for key in signalsref.HEAD_KEYS}
    start = hr.head_text(None) + "\n[head]\n"

    def with_lines(changed: dict) -> str:
        return refused(tmp_path, text=start + "".join((lines | changed).values()))[0]

    for key in lines:
        assert with_lines({key: ""}) == f"head.{key}"
        assert with_lines({key: f"{key} = true\n"}) == f"head.{key}"
    assert with_lines({"speed": "speed = 1\n"}) == "head.speed"
    for key, wrong in (("likelihood_floor", (-0.1, 1.1)), ("point_px", (0, -1)), ("points_least", (3, 37, 6.5)),
                       ("far_off", (2, 0)), ("rounds_most", (0, 1001, 2.5))):
        for value in wrong:
            assert with_lines({key: f"{key} = {value}\n"}) == f"head.{key}", value


def test_the_settings_are_read_as_written(tmp_path):
    """The fixture's `[head]` is this test's settings, and a whole number may be written as a decimal."""
    fixture = message.unpack((rp.FIXTURES / "signals" / "table.bin").read_bytes(), {}).table
    assert signalsref.load(rp.SIGNALS, fixture).head == SETTINGS
    path = tmp_path / "signals.toml"
    path.write_text(hr.head_text(SETTINGS).replace("points_least = 6", "points_least = 6.0"))
    assert signalsref.load(path, hr.table()).head == SETTINGS


def test_another_shape_or_calibration_and_unknown_points_are_refused(tmp_path):
    table = hr.table()
    for key in ("shape", "calibration"):
        other = dataclasses.replace(table, head=dataclasses.replace(table.head, **{key: "other@1"}))
        assert refused(tmp_path, other)[0] == f"head.{key}"
    mixed = tuple(dataclasses.replace(c, role={"face_left": "face_right", "face_right": "face_left"}.get(c.role, c.role))
                  for c in table.cameras)
    assert refused(tmp_path, dataclasses.replace(table, cameras=mixed))[0] == "cameras[0].role"
    key, words = refused(tmp_path, hr.table(names=NAMES[:5]))
    assert key == "head.points_least" and all(name in words for name in NAMES[5:])


def test_points_are_matched_by_name_and_unknown_ones_not_used(tmp_path):
    """Each model has its own order and points of its own; one of the shape's is known to the front camera alone, one to none."""
    known = [n for n in NAMES if n not in ("crown", "nose")]
    lists = {LEFT: ("chin", *known), RIGHT: tuple(reversed(known)), FRONT: ("nose", *known[3:], "mouth_top", *known[:3])}
    table = hr.table()
    table = dataclasses.replace(table, cameras=tuple(dataclasses.replace(c, keypoints=lists.get(k, ("nose",)))
                                                     for k, c in enumerate(table.cameras)))
    heads = np.array([[5, -8, 12, 15, -10, 5]], float)
    drawn = hr.draw(heads)
    rows = []
    for k, camera in enumerate(table.cameras):
        for name in camera.keypoints:
            p = NAMES.index(name) if name in NAMES else None
            there = p is not None and k in FACES
            rows.append((*drawn.pixels[0, k, p], drawn.seen[0, k, p]) if there else (77, 88, 1.0))
    points = np.array([rows], np.float32)
    points[0, len(lists[LEFT]) + len(lists[RIGHT]):][:2] = math.nan  # the body cameras': not due
    points[0, len(lists[LEFT]) + len(lists[RIGHT]):][:2, 2] = 0
    found = hr.cpp(tmp_path, points, drawn.status, the_table=table)
    assert found["state"][0] == State.OFF and found["left_out"][0] == 0
    mm, deg = hr.off(found, heads)
    assert np.abs(mm).max() < 0.01 and np.abs(deg).max() < 0.01
    use = [n in known for n in NAMES]
    assert found["used"][0] == drawn.seen[0, FACES][:, use].sum() + drawn.seen[0, FRONT, NAMES.index("nose")]


def test_the_contract_names_every_setting():
    text = (rp.ROOT / "docs" / "contracts" / "head-fit.md").read_text()
    table = text.split("## The settings")[1].split("##")[0]
    assert tuple(line.split("`")[1] for line in table.splitlines() if line.startswith("| `")) == signalsref.HEAD_KEYS
