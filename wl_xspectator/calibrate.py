"""Makes the calibration file from pictures of a printed board, and checks one (`docs/calibrating.md`). Offline, by
`tools/calibrate.py`: nothing of the camera program or the page imports this, and it alone needs the extra `calibrate`.

OpenCV finds the board's corners and gives each lens and place to start from. The solve is ours: all lenses, all cameras'
places and all the board's places at once, by least squares in which a corner far off counts less. The boards held at
marked places are in it too, each with how well a person can hold one, so that every camera's error in the rig's frame
counts them.

The frames are `calibration.py`'s. The board's own: origin in its middle, x to the right and y down on its print, z into
it. Held upright with its print facing the screen, its x is the rig's x, its y the rig's -y, its z the rig's -z (FACING).
"""

from __future__ import annotations

import datetime
import itertools
import json
import math
import tomllib
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

import numpy as np

from wl_xspectator import calibration as cal
from wl_xspectator.message import SLOTS
from wl_xspectator.rig import Rig, RigError, _Values

LENS = 9  # fx, fy, cx, cy, k1, k2, p1, p2, k3: calibration.LENS
CAMERA = LENS + 6  # and its turn (rad, in its own frame) and its place (mm)
FACING = np.diag([1.0, -1.0, -1.0])
SUFFIXES = (".png", ".pgm")
RECORD_VERSION = 1
ROUNDS = 60  # of the solve, at most, for one set of weights
SETTLED = 1e-4  # of the solve: what is still to be gained, in squared errors: a hundredth of an error
FLOOR_PX = 0.01  # no corner is believed better than this
LEAST_CHECKED = 6  # pictures with a board that two cameras see, for a check to say anything
HEAD_MM = 60.0  # the frame's errors are taken at a cube of this side around the usual place: about a head, ASSUMED
DRAWN_PX = 160  # a square of the board drawn for printing
SCALE_ERRORS = 3  # the print is refused when the marks say its size is off by more than this many of their own errors


class CalibrateError(ValueError):
    """Pictures or files that no calibration can be made from, or checked with. The text is for the person who took them."""


# ---- The board's file ------------------------------------------------------------------------------------------------


class Mark(NamedTuple):
    picture: str
    at: tuple[float, float, float]


@dataclass(frozen=True)
class Board:
    text: str  # the file, as it is written: the record beside a calibration holds it
    squares_x: int
    squares_y: int
    square_mm: float
    marker_mm: float
    dictionary: str
    least_corners: int
    least_pictures: int
    least_shared: int
    least_tilt_deg: float
    least_cover: float
    usual_k: float
    robust_at: float
    most_left_px: float
    held_mm: float
    held_deg: float
    most_off_mm: float
    most_off_deg: float
    marks: tuple[Mark, ...]
    screen: tuple[tuple[float, float, float], ...]
    from_middle: tuple[float, ...]
    screen_off_mm: float
    most_off_px: float

    def corners(self) -> np.ndarray:
        """The inner corners in the board's own frame, in the order of OpenCV's numbers for them: row after row."""
        x = (np.arange(1, self.squares_x) - self.squares_x / 2) * self.square_mm
        y = (np.arange(1, self.squares_y) - self.squares_y / 2) * self.square_mm
        return np.array([(a, b, 0.0) for b in y for a in x])


def _numbers(values: _Values, key: str, count: int, table=None) -> tuple[float, ...]:
    found = values.get(key) if table is None else table
    if not (isinstance(found, list) and len(found) == count and all(cal._finite(v) for v in found)):
        values.fail(f"{key} is not {count} numbers")
    return tuple(float(v) for v in found)


def load_board(path: str | Path) -> Board:
    try:
        text = Path(path).read_bytes().decode()
    except (OSError, UnicodeDecodeError):
        raise CalibrateError(f"{path}: cannot be read") from None
    return board_from(text, str(path))


def board_from(text: str, path: str) -> Board:
    """The board's file from its text; `path` is what an error calls it."""
    try:
        return _board(text, path)
    except tomllib.TOMLDecodeError as no:
        raise CalibrateError(f"{path}: is not TOML: {no}") from None
    except RigError as no:
        raise CalibrateError(str(no)) from None


def _board(text: str, path: str) -> Board:
    top = _Values(path, tomllib.loads(text))

    def table(key):
        found = top.get(key)
        if not isinstance(found, dict):
            top.fail(f"{key} is not a table")
        return _Values(f"{path}: {key}", found)

    read = {}
    for name, whole, real in (
            ("board", ("squares_x", "squares_y"), ("square_mm", "marker_mm")),
            ("pictures", ("least_corners", "least_pictures", "least_shared"), ("least_tilt_deg", "least_cover")),
            ("solve", (), ("usual_k", "robust_at", "most_left_px")),
            ("marks", (), ("held_mm", "held_deg", "most_off_mm", "most_off_deg")),
            ("check", (), ("most_off_px",))):
        values = table(name)
        read |= {key: values.positive_whole(key) for key in whole} | {key: values.positive(key) for key in real}
        if name == "board":
            read["dictionary"] = values.text("dictionary")
            if min(read["squares_x"], read["squares_y"]) < 3:
                values.fail("squares_x and squares_y are not 3 or more")
            if not read["marker_mm"] < read["square_mm"]:
                values.fail("marker_mm is not below square_mm")
        if name == "pictures" and read["least_corners"] < 6:
            values.fail("least_corners is not 6 or more")
        if name == "pictures" and read["least_cover"] > 1:
            values.fail("least_cover is not above 0 and at most 1")
        values.refuse_the_rest()
    marks = []
    listed = top.get("mark")
    if not isinstance(listed, list):
        top.fail("mark is not a list of [[mark]]")
    for k, one in enumerate(listed):
        values = _Values(f"{path}: mark[{k}]", one)
        marks.append(Mark(values.text("picture"), _numbers(values, "at_mm", 3)))
        values.refuse_the_rest()
    if len({m.picture for m in marks}) != len(marks):
        top.fail("mark: a picture is named twice")
    at = np.array([m.at for m in marks]).reshape(-1, 3)
    if len(marks) < 3 or np.linalg.svd(at - at.mean(axis=0))[1][1] < 2 * read["most_off_mm"]:
        top.fail("mark: needs at least three [[mark]], and not in one line")
    if (0.0, 0.0, 0.0) not in [m.at for m in marks]:
        top.fail("mark: none is at [0, 0, 0], the usual place between the eyes")
    values = table("screen")
    rows = values.get("corners_mm")
    if not isinstance(rows, list) or len(rows) != 4:
        values.fail("corners_mm is not 4 corners")
    screen = tuple(_numbers(values, "corners_mm", 3, row) for row in rows)
    taped = _numbers(values, "from_middle_mm", 4)
    screen_off = values.positive("most_off_mm")
    values.refuse_the_rest()
    top.refuse_the_rest()
    for name, corner, tape in zip(("top left", "top right", "bottom right", "bottom left"), screen, taped):
        if abs(math.dist(corner, (0, 0, 0)) - tape) > screen_off:
            values.fail(f"the {name} corner is {math.dist(corner, (0, 0, 0)):.0f} mm from the middle by corners_mm, but "
                        f"{tape:.0f} mm by from_middle_mm: measure both again")
    return Board(text, marks=tuple(marks), screen=screen, from_middle=taped, screen_off_mm=screen_off, **read)


# ---- OpenCV: the corners, and where to start -------------------------------------------------------------------------


def _cv2():
    try:
        import cv2
    except ImportError as no:
        raise CalibrateError(f"OpenCV is missing ({no}): pip install -e '.[calibrate]'") from None
    return cv2


def _charuco(board: Board):
    aruco = _cv2().aruco
    if not (board.dictionary.startswith("DICT_") and hasattr(aruco, board.dictionary)):
        raise CalibrateError(f"board.dictionary: OpenCV has no {board.dictionary}")
    markers = aruco.getPredefinedDictionary(getattr(aruco, board.dictionary))
    needs, has = board.squares_x * board.squares_y // 2, len(markers.bytesList)
    if needs > has:
        raise CalibrateError(f"board.dictionary: {board.dictionary} has {has} markers, and the board needs {needs}")
    return aruco.CharucoBoard((board.squares_x, board.squares_y), board.square_mm, board.marker_mm, markers)


def drawn(board: Board) -> np.ndarray:
    """The board as a picture to print, half a square of white around it, DRAWN_PX a square."""
    size = ((board.squares_x + 1) * DRAWN_PX, (board.squares_y + 1) * DRAWN_PX)
    return _charuco(board).generateImage(size, marginSize=DRAWN_PX // 2)


class View(NamedTuple):
    """One camera's sight of the board in one picture."""

    slot: int
    picture: str
    ids: np.ndarray
    seen: np.ndarray  # n x 2, px


def _files(folder: Path, roles) -> dict[str, list[Path]]:
    """Each picture's file for every slot, by the picture's name."""
    names: list[dict[str, Path]] = []
    for slot, role in enumerate(roles):
        inside = folder / str(slot)
        if not inside.is_dir():
            raise CalibrateError(f"{inside}: no such folder; {role}'s pictures go there")
        here = {}
        for file in sorted(inside.iterdir()):
            if file.suffix.lower() in SUFFIXES and not file.name.startswith("."):
                if file.stem in here:
                    raise CalibrateError(f"{file}: there are two pictures {file.stem}")
                here[file.stem] = file
        names.append(here)
    every = sorted(set().union(*names))
    if not every:
        raise CalibrateError(f"{folder}: holds no picture (.png or .pgm)")
    for name in every:
        without = [role for role, here in zip(roles, names) if name not in here]
        if without:
            raise CalibrateError(f"{folder}: picture {name} is missing for {', '.join(without)}: one moment has the same name in "
                                 "every camera's folder")
    return {name: [here[name] for here in names] for name in every}


def _picture(file: Path, width: int, height: int, role: str) -> np.ndarray:
    cv2 = _cv2()
    image = cv2.imread(str(file), cv2.IMREAD_UNCHANGED)
    if image is None:
        raise CalibrateError(f"{file}: cannot be read as a picture")
    if image.ndim != 2:
        raise CalibrateError(f"{file}: is not gray")
    if image.shape != (height, width):
        raise CalibrateError(f"{file}: is {image.shape[1]} x {image.shape[0]}, but {role}'s pictures are {width} x {height}")
    if image.dtype != np.uint8:  # 10 or 12 bits in 16: how many are used is not in the file
        image = (image * (255.0 / max(1, int(image.max())))).astype(np.uint8)
    return image


def find(folder: str | Path, board: Board, cameras) -> list[View]:
    """The board's corners in every picture. `cameras`: (role, width, height) for each slot."""
    charuco, corners = _charuco(board), board.corners()
    detector = _cv2().aruco.CharucoDetector(charuco)
    views = []
    for name, files in _files(Path(folder), [c[0] for c in cameras]).items():
        for slot, (file, (role, width, height)) in enumerate(zip(files, cameras)):
            seen, ids, _, _ = detector.detectBoard(_picture(file, width, height, role))
            if ids is None or len(ids) < board.least_corners:
                continue
            ids = np.asarray(ids).ravel()
            if np.linalg.matrix_rank(corners[ids] - corners[ids].mean(axis=0)) == 2:  # not all in one line
                views.append(View(slot, name, ids, np.asarray(seen, float).reshape(-1, 2)))
    return views


# ---- The solve -------------------------------------------------------------------------------------------------------


def _turn(w) -> np.ndarray:
    """The rotation by the vector `w`, rad."""
    angle = float(np.linalg.norm(w))
    K = _cross(np.asarray(w, float))
    if angle < 1e-8:
        return np.eye(3) + K
    return np.eye(3) + math.sin(angle) / angle * K + (1 - math.cos(angle)) / angle**2 * K @ K


def _turned(R) -> np.ndarray:
    """The vector whose rotation is `R`, rad."""
    cos = min(1.0, max(-1.0, (np.trace(R) - 1) / 2))
    angle = math.acos(cos)
    out = np.array([R[2, 1] - R[1, 2], R[0, 2] - R[2, 0], R[1, 0] - R[0, 1]]) / 2
    if angle < 1e-6:
        return out
    if angle > math.pi - 1e-4:  # half a turn: the axis is the one direction R leaves alone
        return angle * np.linalg.svd(R - np.eye(3))[2][2]
    return out * angle / math.sin(angle)


def _degrees(R) -> float:
    return math.degrees(np.linalg.norm(_turned(R)))


def _cross(v: np.ndarray) -> np.ndarray:
    x, y, z = np.moveaxis(v, -1, 0)
    zero = np.zeros_like(x)
    return np.stack([np.stack([zero, -z, y], -1), np.stack([z, zero, -x], -1), np.stack([-y, x, zero], -1)], -2)


@dataclass
class Rigging:
    """Every lens and place: x_camera = R (x_rig - C), x_rig = B x_board + b."""

    lens: np.ndarray  # SLOTS x LENS
    R: np.ndarray
    C: np.ndarray
    B: np.ndarray  # one a picture
    b: np.ndarray

    def moved(self, step: np.ndarray) -> Rigging:
        cameras, boards = step[:SLOTS * CAMERA].reshape(SLOTS, CAMERA), step[SLOTS * CAMERA:].reshape(-1, 6)
        return Rigging(self.lens + cameras[:, :LENS],
                       np.array([_turn(w) @ R for w, R in zip(cameras[:, LENS:LENS + 3], self.R)]),
                       self.C + cameras[:, LENS + 3:],
                       np.array([_turn(w) @ B for w, B in zip(boards[:, :3], self.B)]).reshape(-1, 3, 3),
                       self.b + boards[:, 3:])

    def framed(self, F: np.ndarray, origin: np.ndarray) -> Rigging:
        """The same in another frame: x_new = F (x - origin)."""
        return Rigging(self.lens, self.R @ F.T, (self.C - origin) @ F.T, F @ self.B, (self.b - origin) @ F.T)

    def project(self, slot: int, board: int, points: np.ndarray, derive: bool = False):
        """Where a camera sees points of a board; with `derive`, also the derivatives by the camera's numbers and by the
        board's. None with a point behind the camera."""
        fx, fy, cx, cy, k1, k2, p1, p2, k3 = self.lens[slot]
        arm = points @ self.B[board].T
        X = (arm + self.b[board] - self.C[slot]) @ self.R[slot].T
        if not np.all(X[:, 2] > 0):
            return None
        x, y = X[:, 0] / X[:, 2], X[:, 1] / X[:, 2]
        s = x * x + y * y
        radial = 1 + s * (k1 + s * (k2 + s * k3))
        u = x * radial + 2 * p1 * x * y + p2 * (s + 2 * x * x)
        v = y * radial + p1 * (s + 2 * y * y) + 2 * p2 * x * y
        at = np.stack([fx * u + cx, fy * v + cy], -1)
        if not derive:
            return at
        slope = k1 + s * (2 * k2 + s * 3 * k3)
        across = 2 * x * y * slope + 2 * p1 * x + 2 * p2 * y
        bend = np.empty((len(x), 2, 2))
        bend[:, 0, 0] = fx * (radial + 2 * x * x * slope + 2 * p1 * y + 6 * p2 * x)
        bend[:, 0, 1], bend[:, 1, 0] = fx * across, fy * across
        bend[:, 1, 1] = fy * (radial + 2 * y * y * slope + 6 * p1 * y + 2 * p2 * x)
        flat = np.zeros((len(x), 2, 3))
        flat[:, 0, 0] = flat[:, 1, 1] = 1 / X[:, 2]
        flat[:, 0, 2], flat[:, 1, 2] = -x / X[:, 2], -y / X[:, 2]
        by = bend @ flat
        zero, one = np.zeros_like(x), np.ones_like(x)
        lens = np.stack([
            np.stack([u, zero, one, zero, fx * x * s, fx * x * s**2, 2 * fx * x * y, fx * (s + 2 * x * x), fx * x * s**3], -1),
            np.stack([zero, v, zero, one, fy * y * s, fy * y * s**2, fy * (s + 2 * y * y), 2 * fy * x * y, fy * y * s**3], -1),
        ], 1)
        by_rig = by @ self.R[slot]
        camera = np.concatenate([lens, -by @ _cross(X), -by_rig], axis=2)
        return at, camera, np.concatenate([-by_rig @ _cross(arm), by_rig], axis=2)


class Held(NamedTuple):
    """What is believed of a board before its pictures: its place and turn, and one standard deviation of each."""

    board: int
    at: np.ndarray
    mm: float
    rad: float


def _off(now: Rigging, seen, corners) -> list[np.ndarray] | None:
    """What is left of each view, px: `seen` is (slot, board, ids, places) for each."""
    out = []
    for slot, board, ids, places in seen:
        at = now.project(slot, board, corners[ids])
        if at is None:
            return None
        out.append(places - at)
    return out


def _weights(off, sigma, robust_at):
    """Of each corner, how much it counts: 1 / sigma^2, and less the farther off it is past `robust_at` sigmas (Huber)."""
    out = []
    for r, s in zip(off, sigma):
        far = np.linalg.norm(r, axis=1) / s
        out.append(np.minimum(1.0, robust_at / np.maximum(far, 1e-12)) / s**2)
    return out


def _cost(now, seen, corners, sigma, robust_at, usual_k, held):
    off = _off(now, seen, corners)
    if off is None:
        return math.inf
    total = 0.0
    for r, s in zip(off, sigma):
        far = np.linalg.norm(r, axis=1) / s
        total += float(np.sum(far**2 - np.maximum(0.0, far - robust_at) ** 2))  # Huber's, twice over
    if usual_k:
        total += float(np.sum((now.lens[:, [4, 5, 8]] / usual_k) ** 2))
    for h in held:
        total += float(np.sum(((now.b[h.board] - h.at) / h.mm) ** 2))
        total += float(np.sum((_turned(now.B[h.board] @ FACING.T) / h.rad) ** 2))
    return total


def _normal(now, seen, corners, sigma, robust_at, usual_k, held):
    size = SLOTS * CAMERA + 6 * len(now.b)
    N, toward = np.zeros((size, size)), np.zeros(size)
    for (slot, board, ids, places), s in zip(seen, sigma):
        at, by_camera, by_board = now.project(slot, board, corners[ids], derive=True)
        off = places - at
        w = _weights([off], [s], robust_at)[0]
        J = np.concatenate([by_camera, by_board], axis=2)
        weighed = J * w[:, None, None]
        where = np.r_[slot * CAMERA:(slot + 1) * CAMERA, SLOTS * CAMERA + 6 * board:SLOTS * CAMERA + 6 * board + 6]
        N[np.ix_(where, where)] += np.tensordot(weighed, J, axes=((0, 1), (0, 1)))
        toward[where] += np.tensordot(weighed, off, axes=((0, 1), (0, 1)))
    if usual_k:
        for slot in range(SLOTS):
            for k in (4, 5, 8):
                N[slot * CAMERA + k, slot * CAMERA + k] += 1 / usual_k**2
                toward[slot * CAMERA + k] -= now.lens[slot, k] / usual_k**2
    for h in held:
        k = SLOTS * CAMERA + 6 * h.board
        N[range(k, k + 3), range(k, k + 3)] += 1 / h.rad**2
        toward[k:k + 3] -= _turned(now.B[h.board] @ FACING.T) / h.rad**2
        N[range(k + 3, k + 6), range(k + 3, k + 6)] += 1 / h.mm**2
        toward[k + 3:k + 6] -= (now.b[h.board] - h.at) / h.mm**2
    return N, toward


def _settle(now: Rigging, seen, corners, sigma, free, robust_at=math.inf, usual_k=0.0, held=()) -> Rigging:
    """Least squares over the numbers that are `free`, each step damped (Levenberg and Marquardt). It ends when an undamped step has
    next to nothing to gain, never because the last one gained little: a damped step hardly moves what the pictures do not
    hold, the rig's frame, however far off that is."""
    args = (seen, corners, sigma, robust_at, usual_k, held)
    damp, cost = 1e-4, _cost(now, *args)
    if not math.isfinite(cost):
        raise CalibrateError("the cameras' pictures contradict each other: a board one camera sees would be behind another. Look "
                             "whether the pictures of two cameras are swapped")
    for _ in range(ROUNDS):
        N, toward = _normal(now, *args)
        N, toward = N[np.ix_(free, free)], toward[free]
        scale = np.diag(N) + 1e-12
        if toward @ np.linalg.solve(N + np.diag(1e-12 * scale), toward) <= SETTLED:
            return now
        while damp < 1e12:
            step = np.zeros(len(free))
            step[free] = np.linalg.solve(N + np.diag(damp * scale), toward)
            tried = now.moved(step)
            then = _cost(tried, *args)
            if then <= cost:
                break
            damp *= 10
        else:
            return now
        now, cost, damp = tried, then, max(1e-12, damp / 10)
    raise CalibrateError("the solve does not settle: take more pictures, of more places and tilts")


# ---- Pictures to a calibration ---------------------------------------------------------------------------------------


class Error(NamedTuple):
    """One standard deviation of what the solve gives for one camera."""

    lens: tuple[float, ...]  # as calibration.LENS
    turn_deg: tuple[float, float, float]  # about its own x, y and z
    place_mm: tuple[float, float, float]  # of its center, along the rig's x, y and z


class Made(NamedTuple):
    calibration: cal.Calibration
    errors: tuple[Error, ...]
    pictures: tuple[int, ...]  # that count, for each camera
    corners: tuple[int, ...]
    far: tuple[int, ...]  # corners that count less than fully
    scale: float  # how many times as large as the board's file says the print is, by the marked places
    scale_error: float  # of that, one standard deviation, from `held_mm`


def _tilt(turns) -> float:
    """The largest angle between two boards' directions, degrees."""
    ahead = np.array([R[:, 2] for R in turns])
    return math.degrees(math.acos(min(1.0, max(-1.0, float((ahead @ ahead.T).min())))))


def _enough(board: Board, views, cameras) -> None:
    """Refuses, by the camera's role, pictures that no calibration can rest on. The tilts come later (`_start`)."""
    per = Counter(v.slot for v in views)
    for slot, (role, width, height) in enumerate(cameras):
        if per[slot] < board.least_pictures:
            raise CalibrateError(f"{role}: the board was found in {per[slot]} of its pictures, and at least {board.least_pictures} "
                                 f"are needed (with {board.least_corners} corners or more in each)")
    groups = _groups(views, range(SLOTS), board.least_shared)
    if len(groups) > 1:
        role = [c[0] for c in cameras]
        alone = [slot for group in groups[1:] for slot in group]
        shared = _shared(views)
        most = {s: max(shared[frozenset((s, o))] for o in range(SLOTS) if o not in next(g for g in groups if s in g))
                for s in alone}
        why = "; ".join(f"{role[s]} shares the board with one of the others in {most[s]} pictures at most" for s in alone)
        raise CalibrateError(f"{', '.join(role[s] for s in alone)}: cannot be tied to {', '.join(role[s] for s in groups[0])}: "
                             f"{why}, and {board.least_shared} are needed. Hold the board where both see it")
    for slot, (role, width, height) in enumerate(cameras):
        places = np.concatenate([v.seen for v in views if v.slot == slot])
        for side, span, whole in zip(("width", "height"), np.ptp(places, axis=0), (width, height)):
            if span < board.least_cover * whole:
                raise CalibrateError(f"{role}: the board covers {span / whole:.0%} of its picture's {side}, and "
                                     f"{board.least_cover:.0%} is needed: hold it nearer the picture's edges too")


def _shared(views) -> Counter:
    """In how many pictures each two cameras both see the board."""
    by = {}
    for v in views:
        by.setdefault(v.picture, set()).add(v.slot)
    return Counter(frozenset(two) for slots in by.values() for two in itertools.combinations(sorted(slots), 2))


def _groups(views, slots, least: int) -> list[list[int]]:
    """The cameras that are tied together by at least `least` shared pictures, the largest group first."""
    shared, left, out = _shared(views), set(slots), []
    while left:
        group, new = set(), {min(left)}
        while new:
            group |= new
            new = {o for o in left - group if any(shared[frozenset((o, s))] >= least for s in group)}
        left -= group
        out.append(sorted(group))
    return sorted(out, key=lambda g: (-len(g), g))


def _tells_a_pose(at: np.ndarray) -> bool:
    """Whether the board's corners at `at` fix how it stands from their picture alone. A row of them and one beside it do not: a
    whole family of views gives the same picture, nearly, and OpenCV starts such a board anywhere."""
    x, y = (at[:, :2] - at[:, :2].mean(axis=0)).T / np.ptp(at[:, :2])
    one, none = np.ones(len(at)), np.zeros((len(at), 3))
    rows = np.stack([x, y, one], axis=1)
    A = np.block([[rows, none, -x[:, None] * rows], [none, rows, -y[:, None] * rows]])  # a homography's equations
    return bool(len(at) >= 4 and np.linalg.svd(A, compute_uv=False)[7] > 1e-6)


def _start(board: Board, views, cameras, pictures) -> Rigging:
    """Each lens and place, from OpenCV's own solve of each camera alone, all in the first camera's frame."""
    cv2, corners = _cv2(), board.corners()
    lens, pose = np.zeros((SLOTS, LENS)), {}
    for slot, (role, width, height) in enumerate(cameras):
        every = [v for v in views if v.slot == slot]
        mine = [v for v in every if _tells_a_pose(corners[v.ids])]
        if len(mine) < 3:
            raise CalibrateError(f"{role}: only {len(mine)} of its pictures show more of the board than one row and a corner, and 3 are needed: "
                                 "hold more of the board in the picture")
        flat = [corners[v.ids].astype(np.float32) for v in mine]
        seen = [v.seen.astype(np.float32).reshape(-1, 1, 2) for v in mine]
        side = max(width, height)
        K = cv2.initCameraMatrix2D(flat, seen, (width, height), 1.0)
        if not (np.all(np.isfinite(K)) and side / 2 < K[0, 0] < 20 * side):
            K = np.array([[2.0 * side, 0, (width - 1) / 2], [0, 2.0 * side, (height - 1) / 2], [0, 0, 1]])
        flags = (cv2.CALIB_USE_INTRINSIC_GUESS | cv2.CALIB_FIX_PRINCIPAL_POINT | cv2.CALIB_FIX_ASPECT_RATIO |
                 cv2.CALIB_ZERO_TANGENT_DIST | cv2.CALIB_FIX_K2 | cv2.CALIB_FIX_K3)
        try:
            _, K, bent, turns, shifts = cv2.calibrateCamera(flat, seen, (width, height), K, np.zeros(5), flags=flags)
        except cv2.error as no:
            raise CalibrateError(f"{role}: OpenCV cannot start from its pictures: {no}") from None
        turns = [cv2.Rodrigues(w)[0] for w in turns]
        if _tilt(turns) < board.least_tilt_deg:
            raise CalibrateError(f"{role}: the board is at one angle in all {len(mine)} of its pictures that show more of it than one row "
                                 f"and a corner (they differ by {_tilt(turns):.0f} degrees, and {board.least_tilt_deg:.0f} are needed): tilt it differently from picture to picture")
        lens[slot] = [K[0, 0], K[1, 1], K[0, 2], K[1, 2], *bent.ravel()[:5]]
        for v, R, t in zip(mine, turns, shifts):
            pose[slot, v.picture] = (R, t.ravel())
        for v in every:
            if (slot, v.picture) not in pose:  # now that the lens is known
                ok, w, t = cv2.solvePnP(corners[v.ids], v.seen.reshape(-1, 1, 2), K, bent, flags=cv2.SOLVEPNP_SQPNP)
                if not ok:
                    raise CalibrateError(f"{role}: picture {v.picture} shows too little of the board: leave it out of its folder")
                pose[slot, v.picture] = (cv2.Rodrigues(w)[0], t.ravel())
    # Camera by camera, each tied to one that is placed already, by the shared picture that suits the others best.
    shared, placed = _shared(views), {0: (np.eye(3), np.zeros(3))}  # x_camera = R x + t
    by = {(v.slot, v.picture): v for v in views}

    def miss(slot, R, t, v):
        """How far off, px, a view is with the board at (R, t) in the camera's own frame."""
        one = Rigging(lens, np.array([np.eye(3)] * SLOTS), np.zeros((SLOTS, 3)), R[None], t[None])
        off = _off(one, [(slot, 0, v.ids, v.seen)], corners)
        return 1e6 if off is None else float(np.sqrt(np.mean(off[0] ** 2)))

    while len(placed) < SLOTS:
        slot, near = max(((o, s) for s in placed for o in range(SLOTS) if o not in placed),
                         key=lambda two: shared[frozenset(two)])
        both = [p for p in pictures if (slot, p) in pose and (near, p) in pose]
        ties = []
        for p in both:
            (R1, t1), (R2, t2) = pose[near, p], pose[slot, p]
            ties.append((R2 @ R1.T, t2 - R2 @ R1.T @ t1))
        R, t = min(ties, key=lambda tie: np.median(
            [miss(slot, tie[0] @ pose[near, p][0], tie[0] @ pose[near, p][1] + tie[1], by[slot, p]) for p in both]))
        placed[slot] = (R @ placed[near][0], R @ placed[near][1] + t)
    B, b = [], []
    for p in pictures:
        sees = [s for s in range(SLOTS) if (s, p) in pose]
        tries = [(placed[s][0].T @ pose[s, p][0], placed[s][0].T @ (pose[s, p][1] - placed[s][1])) for s in sees]
        best = min(tries, key=lambda at: sum(
            miss(s, placed[s][0] @ at[0], placed[s][0] @ at[1] + placed[s][1], by[s, p]) for s in sees))
        B.append(best[0])
        b.append(best[1])
    return Rigging(lens, np.array([placed[s][0] for s in range(SLOTS)]),
                   np.array([-placed[s][0].T @ placed[s][1] for s in range(SLOTS)]), np.array(B), np.array(b))


def _scatter(off, seen) -> list[float]:
    """Each view's sigma, px a side: its camera's, from the middle of how far its corners are off."""
    out = {}
    for slot in {v[0] for v in seen}:
        far = np.concatenate([np.linalg.norm(r, axis=1) for r, v in zip(off, seen) if v[0] == slot])
        out[slot] = max(FLOOR_PX, float(np.median(far)) / math.sqrt(2 * math.log(2)))  # the median of a Rayleigh
    return [out[v[0]] for v in seen]


def scale_error(board: Board) -> float:
    """How well the marks tell the size of the print, one standard deviation as a share: `held_mm` at each of them, against how
    far they lie from their middle, all taken together."""
    at = np.array([m.at for m in board.marks])
    return board.held_mm / float(np.linalg.norm(at - at.mean(axis=0)))


def _scale(now: Rigging, board: Board, pictures) -> tuple[float, bool]:
    """How many times as large as the board's file says the print is: the marked places were measured in true mm, and the
    solve's mm come from `square_mm`. And whether the marks fit together at that size."""
    at = np.array([m.at for m in board.marks])
    there = now.b[[pictures.index(m.picture) for m in board.marks]]
    at, there = at - at.mean(axis=0), there - there.mean(axis=0)
    U, held, V = np.linalg.svd(at.T @ there)
    proper = np.array([1.0, 1.0, np.sign(np.linalg.det(U @ V))])  # never a mirror image
    times = float(held @ proper / np.sum(there**2))
    off = np.linalg.norm(at - times * there @ (U * proper @ V).T, axis=1)
    return times, bool(times > 0 and off.max() <= board.most_off_mm)


def _at_marks(now: Rigging, board: Board, pictures) -> Rigging:
    """In the rig's frame, by the marked boards; refused when they do not stand as the board's file says."""
    marks = [(m, pictures.index(m.picture)) for m in board.marks]
    fits = []
    for m, k in marks:  # the frame as this board alone gives it, and which of the others agree
        there = now.framed(FACING @ now.B[k].T, now.b[k])
        there.b = there.b + np.array(m.at)
        there.C = there.C + np.array(m.at)
        off = [(there.b[j] - np.array(o.at), _degrees(there.B[j] @ FACING.T)) for o, j in marks]
        agree = [np.linalg.norm(d) <= board.most_off_mm and a <= board.most_off_deg for d, a in off]
        fits.append((sum(agree), m.at == (0.0, 0.0, 0.0), there, agree, off, m))
    best = max(fits, key=lambda f: f[:2])
    if best[0] < len(marks):
        _, _, there, agree, off, base = best
        lines, flipped = [], []
        for (m, k), good, (_, turned) in zip(marks, agree, off):
            if not good:
                x, y, z = there.b[k]
                lines.append(f"{m.picture} is at ({m.at[0]:g}, {m.at[1]:g}, {m.at[2]:g}) by the board's file, but stood at "
                             f"({x:.0f}, {y:.0f}, {z:.0f}), turned by {turned:.0f} degrees")
                flipped.append([axis for axis, a, was in zip(("left and right", "up and down", "ahead and back"), m.at, (x, y, z))
                                if abs(a) > board.most_off_mm and abs(a + was) <= 2 * board.most_off_mm])
        hints = sorted({axis for axes in flipped for axis in axes})
        hint = (f". It looks as if {' and '.join(hints)} were swapped, or a board was held upside down" if hints else
                ". A board was held turned" if any(a > 90 for _, a in off) else "")
        raise CalibrateError(f"the marked boards do not fit together. Seen from {base.picture}: {'; '.join(lines)}{hint}. "
                             "Correct the file, or take those pictures again")
    return best[2]


def _between_marks(now: Rigging, held) -> Rigging:
    """The frame that fits all the marked boards best together, and changes nothing of what the pictures say."""
    for _ in range(ROUNDS):
        off, by = [], []
        for h in held:
            off += [(now.b[h.board] - h.at) / h.mm, _turned(now.B[h.board] @ FACING.T) / h.rad]
            by.append(np.block([[-_cross(now.b[h.board]) / h.mm, np.eye(3) / h.mm], [np.eye(3) / h.rad, np.zeros((3, 3))]]))
        step = -np.linalg.lstsq(np.concatenate(by), np.concatenate(off), rcond=None)[0]
        F = _turn(step[:3])
        now = now.framed(F, -F.T @ step[3:])
        if np.abs(step).max() < 1e-9:  # rad and mm
            break
    return now


def _frame_errors(now: Rigging, faces: dict[int, str], covariance: np.ndarray) -> tuple[tuple[float, ...], tuple[float, ...]]:
    """What the calibration alone puts a head at the usual place off by, the same in every set: one standard deviation of its
    place along x, y and z, mm, and of its turn about them, degrees. The head is a cube's corners, which all face cameras see;
    `covariance` is of all cameras' numbers."""
    corners = HEAD_MM / 2 * np.array(list(itertools.product((-1, 1), repeat=3)), float)
    there = Rigging(now.lens, now.R, now.C, np.eye(3)[None], np.zeros((1, 3)))
    normal, by_cameras = np.zeros((6, 6)), np.zeros((6, SLOTS * CAMERA))
    for slot, role in faces.items():
        seen = there.project(slot, 0, corners, derive=True)
        if seen is None:
            raise CalibrateError(f"{role}: the usual place between the eyes comes out behind it")
        _, by_camera, by_head = seen
        normal += np.tensordot(by_head, by_head, axes=((0, 1), (0, 1)))
        by_cameras[:, slot * CAMERA:(slot + 1) * CAMERA] = np.tensordot(by_head, by_camera, axes=((0, 1), (0, 1)))
    moves = np.linalg.solve(normal, by_cameras)  # what the cameras' errors make of the head, but for its sign
    error = np.sqrt(np.diag(moves @ covariance @ moves.T))
    return tuple(map(float, error[3:])), tuple(map(float, np.degrees(error[:3])))


def _sides(now: Rigging, cameras) -> None:
    """Whether every camera stands on the side its role says: a turned frame, or two folders swapped, does not."""
    for (role, _, _), at in zip(cameras, now.C):
        side = 1 if role.endswith("_left") else -1 if role.endswith("_right") else 0
        if side * at[0] < 0:
            raise CalibrateError(f"{role}: comes out on the animal's {'right' if side > 0 else 'left'}, {abs(at[0]):.0f} mm from the "
                                 "middle: the pictures of two cameras are swapped, or the marked boards did not face the "
                                 "screen")
        if role == "face_front" and at[2] < 0:
            raise CalibrateError(f"{role}: comes out behind the animal, {-at[2]:.0f} mm from the middle: the pictures of two cameras are "
                                 "swapped, or the marked boards did not face the screen")


def solve(views: list[View], board: Board, rig: Rig, made: str) -> Made:
    """The calibration of `rig` from the board's corners, with its errors; or CalibrateError, saying which camera and why."""
    cameras = [(s.role, s.camera.width_px, s.camera.height_px) for s in rig.slots]
    _enough(board, views, cameras)
    pictures = sorted({v.picture for v in views})
    for m in board.marks:
        if m.picture not in pictures:
            raise CalibrateError(f"the marked picture {m.picture}: no camera finds the board in it")
    corners = board.corners()
    seen = [(v.slot, pictures.index(v.picture), v.ids, v.seen) for v in views]
    now = _start(board, views, cameras, pictures)
    free = np.ones(SLOTS * CAMERA + 6 * len(pictures), bool)

    def settled(now, held, times):
        for _ in range(times):  # the weights follow what is left over, and that the weights
            sigma = _scatter(_off(now, seen, corners), seen)
            now = _settle(now, seen, corners, sigma, free, board.robust_at, board.usual_k, held)
        return now

    now = settled(now, (), 3)
    off = _off(now, seen, corners)
    left = {(v.slot, v.picture): float(np.median(np.linalg.norm(r, axis=1))) for v, r in zip(views, off)}
    (slot, picture), most = max(left.items(), key=lambda item: item[1])
    if most > board.most_left_px:
        raise CalibrateError(f"{cameras[slot][0]}: picture {picture} is left {most:.1f} px off, and at most {board.most_left_px:g} is taken: "
                             "the board moved between the cameras' pictures, or was bent, or a camera was moved. Leave "
                             "that picture out of every folder, or take them again")
    scale, together = _scale(now, board, pictures)
    wrong, most = abs(scale - 1), SCALE_ERRORS * scale_error(board)
    if not (wrong > most and together):  # marks swapped or turned over are named first
        now = _at_marks(now, board, pictures)
    if wrong > most:
        raise CalibrateError(
            f"the print's squares are not {board.square_mm:g} mm: by the marked places a square measures {board.square_mm * scale:.1f} mm, "
            f"{100 * wrong:.1f} % {'more' if scale > 1 else 'less'} than square_mm says. That is more than the marks' own uncertainty "
            f"(held_mm = {board.held_mm:g}) explains, {100 * most:.1f} %. Measure the print again with calipers, across all its "
            "squares, and correct square_mm and marker_mm; or the marked places were measured wrong")
    held = [Held(pictures.index(m.picture), np.array(m.at), board.held_mm, math.radians(board.held_deg)) for m in board.marks]
    now = settled(_between_marks(now, held), held, 2)
    _sides(now, cameras)

    off = _off(now, seen, corners)
    sigma = _scatter(off, seen)
    N, _ = _normal(now, seen, corners, sigma, board.robust_at, board.usual_k, held)
    count = 2 * sum(len(v.ids) for v in views)
    # Fewer numbers are left free than were seen, and what is left over is smaller for it.
    covariance = (np.linalg.inv(N) * count / (count - len(N)))[:SLOTS * CAMERA, :SLOTS * CAMERA]
    spread = np.sqrt(np.diag(covariance)).reshape(SLOTS, CAMERA)
    errors = tuple(Error(tuple(map(float, e[:LENS])), tuple(map(float, np.degrees(e[LENS:LENS + 3]))),
                         tuple(map(float, e[LENS + 3:]))) for e in spread)
    found, far = [], []
    for slot, s in enumerate(rig.slots):
        mine = [(r, g) for r, g, v in zip(off, sigma, seen) if v[0] == slot]
        rms = math.sqrt(np.mean(np.concatenate([np.sum(r**2, axis=1) for r, _ in mine])))
        far.append(int(sum(np.sum(np.linalg.norm(r, axis=1) > board.robust_at * g) for r, g in mine)))
        U, _, V = np.linalg.svd(now.R[slot])
        R = U @ V
        found.append(cal.Camera(s.role, s.serial, s.camera.width_px, s.camera.height_px, *map(float, now.lens[slot]),
                                tuple(tuple(map(float, row)) for row in R), tuple(map(float, -R @ now.C[slot])), rms))
    per = Counter(v.slot for v in views)
    try:
        calibration = cal.Calibration(made, tuple(found), board.screen,
                                      *_frame_errors(now, {k: role for k, (role, _, _) in enumerate(cameras) if role.startswith("face_")}, covariance))
    except cal.CalibrationError as no:
        raise CalibrateError(f"what the pictures and the board's file give is no calibration: {no}") from None
    return Made(calibration, errors, tuple(per[s] for s in range(SLOTS)),
                tuple(sum(len(v.ids) for v in views if v.slot == s) for s in range(SLOTS)), tuple(far), scale,
                scale_error(board))


# ---- The files -------------------------------------------------------------------------------------------------------


def record_path(out: str | Path) -> Path:
    """Where the record of how a calibration was made is: beside it."""
    return Path(out).with_suffix(".made.json")


def make(folder, board_file, rig: Rig, out, made: str | None = None) -> Made:
    """Pictures to a calibration file and its record. Neither may be there already."""
    out, board = Path(out), load_board(board_file)
    for file in (out, record_path(out)):
        if file.exists():
            raise CalibrateError(f"{file}: is there already; a calibration is never written over")
    views = find(folder, board, [(s.role, s.camera.width_px, s.camera.height_px) for s in rig.slots])
    found = solve(views, board, rig, made or datetime.date.today().isoformat())
    record = {"version": RECORD_VERSION, "calibration": found.calibration.id, "cameras": [
        {"role": c.role, "pictures": n, "corners": m, "far_off": f, "rms_px": c.rms_px,
         "error": dict(zip(cal.LENS, e.lens)) | {"turn_deg": e.turn_deg, "place_mm": e.place_mm}}
        for c, e, n, m, f in zip(found.calibration.cameras, found.errors, found.pictures, found.corners, found.far)],
        "board": board.text}
    with record_path(out).open("x") as f:
        f.write(json.dumps(record, indent=1, allow_nan=False) + "\n")
    with out.open("x") as f:
        f.write(cal.file_text(found.calibration))
    return found


# ---- Whether a calibration still fits --------------------------------------------------------------------------------


class Moved(NamedTuple):
    mm: float
    deg: float


class Checked(NamedTuple):
    off_px: tuple[float | None, ...]  # each camera's root mean square distance; None: it shared no board;
    #: infinite: no place of the boards suits the cameras at all
    moved: dict[int, Moved]  # the cameras that no longer fit, and about how much they moved
    fits: bool
    told: bool  # False: they do not fit together, and which one moved cannot be said


def compare(views: list[View], board: Board, found: cal.Calibration) -> Checked:
    """How far the cameras are from where the calibration has them, by boards held anywhere. Only cameras that moved
    against each other show: not all of them moved together, and not the screen."""
    corners = board.corners()
    lens = np.array([[getattr(c, key) for key in cal.LENS] for c in found.cameras])
    R, C = np.array([c.matrix() for c in found.cameras]), np.array([c.center() for c in found.cameras])
    cv2, limit = _cv2(), board.most_off_px

    def boards(slots):
        """The boards at least two of `slots` see, placed by them with the cameras where the file has them; None when no
        place suits them at all."""
        per = Counter(v.picture for v in views if v.slot in slots)
        pictures = sorted(p for p, n in per.items() if n >= 2)
        mine = [v for v in views if v.slot in slots and v.picture in pictures]
        seen = [(v.slot, pictures.index(v.picture), v.ids, v.seen) for v in mine]
        B, b = np.zeros((len(pictures), 3, 3)), np.zeros((len(pictures), 3))
        for k, p in enumerate(pictures):
            best = math.inf
            for v in (v for v in mine if v.picture == p):
                K = np.array([[lens[v.slot, 0], 0, lens[v.slot, 2]], [0, lens[v.slot, 1], lens[v.slot, 3]], [0, 0, 1]])
                _, turns, shifts, _ = cv2.solvePnPGeneric(corners[v.ids], v.seen.copy(), K, lens[v.slot, 4:], flags=cv2.SOLVEPNP_IPPE)
                for w, t in zip(turns, shifts):  # a flat board can be taken for its mirror image: the others tell
                    B1, b1 = R[v.slot].T @ cv2.Rodrigues(w)[0], R[v.slot].T @ t.ravel() + C[v.slot]
                    off = _off(Rigging(lens, R, C, B1[None], b1[None]),
                               [(o.slot, 0, o.ids, o.seen) for o in mine if o.picture == p], corners)
                    miss = 1e12 if off is None else sum(float(np.sum(r**2)) for r in off)
                    if miss < best:
                        best, B[k], b[k] = miss, B1, b1
        free = np.r_[np.zeros(SLOTS * CAMERA, bool), np.ones(6 * len(pictures), bool)]
        try:
            return _settle(Rigging(lens, R, C, B, b), seen, corners, [1.0] * len(seen), free), pictures
        except CalibrateError:
            return None

    def rms(now, pictures, slot):
        mine = [(v.slot, pictures.index(v.picture), v.ids, v.seen) for v in views if v.slot == slot and v.picture in pictures]
        off = _off(now, mine, corners) if mine else None
        return None if off is None else math.sqrt(np.mean(np.concatenate([np.sum(r**2, axis=1) for r in off])))

    whole = _groups(views, range(SLOTS), 1)[0]
    if len(whole) < 2:
        raise CalibrateError("no picture shows the board to two cameras at once: hold it where two or more see it")
    at = boards(whole)
    together = [None if s not in whole else rms(*at, s) if at else math.inf for s in range(SLOTS)]
    if all(together[s] is not None and together[s] <= limit for s in whole):
        return Checked(tuple(together), {}, len(whole) == SLOTS, True)
    # The most cameras that still fit each other; the rest moved. Two that agree prove nothing about the others.
    for size in range(len(whole) - 1, 2, -1):
        good = []
        for slots in itertools.combinations(whole, size):
            if len(_groups([v for v in views if v.slot in slots], slots, 1)) == 1:
                at = boards(slots)
                off = {s: rms(*at, s) if at else None for s in slots}
                if all(o is not None and o <= limit for o in off.values()):
                    good.append((slots, at, off))
        if len(good) > 1:
            break
        if good:
            slots, (now, pictures), off = good[0]
            moved = {}
            for s in set(whole) - set(slots):
                off[s] = rms(now, pictures, s)
                mine = [(s, pictures.index(v.picture), v.ids, v.seen) for v in views if v.slot == s and v.picture in pictures]
                if not mine:
                    return Checked(tuple(together), {}, False, False)
                if off[s] is None:  # the boards are behind it: it is somewhere else altogether
                    off[s], moved[s] = math.inf, Moved(math.inf, math.inf)
                    continue
                free = np.zeros(SLOTS * CAMERA + 6 * len(pictures), bool)
                free[s * CAMERA + LENS:(s + 1) * CAMERA] = True
                new = _settle(now, mine, corners, [1.0] * len(mine), free)
                moved[s] = Moved(float(np.linalg.norm(new.C[s] - C[s])), _degrees(new.R[s] @ R[s].T))
            return Checked(tuple(off.get(s) for s in range(SLOTS)), moved, False, True)
    return Checked(tuple(together), {}, False, False)


def check(folder, file, board_file=None) -> tuple[cal.Calibration, Checked]:
    """`compare` for new pictures and a calibration file. The board is the record's, unless another file names it. Writes
    nothing."""
    file = Path(file)
    try:
        found = cal._parsed(file)
    except cal.CalibrationError as no:
        raise CalibrateError(f"{file}: {no}") from None
    if board_file is None:
        board = _board_of(record_path(file), found)
    else:
        board = load_board(board_file)
    views = find(folder, board, [(c.role, c.width_px, c.height_px) for c in found.cameras])
    shared = sum(n >= 2 for n in Counter(v.picture for v in views).values())
    if shared and shared < LEAST_CHECKED:  # with none, `compare` says what to do
        raise CalibrateError(f"{folder}: two cameras see the board in {shared} of the pictures, and at least {LEAST_CHECKED} are "
                             "needed to say whether the calibration still fits")
    return found, compare(views, board, found)


def _board_of(record: Path, found: cal.Calibration) -> Board:
    try:
        held = json.loads(record.read_text())
        text, of = held["board"], held["calibration"]
    except (OSError, ValueError, KeyError, TypeError):
        raise CalibrateError(f"{record}: cannot be read; it says which board the calibration was made with. Name the board's file "
                             "with --board") from None
    if of != found.id:
        raise CalibrateError(f"{record}: is of the calibration {of}, not of {found.id}")
    return board_from(text, f"{record}: board")
