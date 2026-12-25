"""An animal's head in 3D (`docs/contracts/head-shape.md`): the shape file, and the two ways one is made.

- `Shape.load(path)` reads a shape and refuses one no person has accepted; `Shape.read` reads one still to be accepted.
- `from_marks(marks)` makes one from points marked on a scan, placed in space in any way.
- `from_video(sets, calibration, zero, ...)` makes one from what several cameras saw of a moving head, and the four places
  of the zero a person marked in some of the pictures. Always provisional.
- `accept(path)` is the one step that marks a file as accepted, for a person to take.
- `file_text(shape)` writes the file.

The shape's frame is the head's own, and the rig's when all three angles are 0 (the head tracking design's §4): origin
between the eyes, x to the animal's left, y up, z out of the face toward the screen, mm, right-handed. Offline: none of
this runs in a session but `Shape.load`, which `include/xspectator/head_shape.hpp` does too.
"""

from __future__ import annotations

import copy
import itertools
import json
import math
from dataclasses import dataclass, replace
from pathlib import Path
from typing import NamedTuple

import numpy as np

from wl_xspectator.calibration import Calibration
from wl_xspectator.message import MAX_KEYPOINTS, MAX_NAME_BYTES, SLOTS

KEYS = ("version", "name", "made_from", "provisional", "accepted_by_person", "zero_error_deg", "zero_error_mm", "points")
POINT_KEYS = ("name", "mm", "error_mm")
MARKS_KEYS = ("version", "name", "points", "zero")
ZERO_KEYS = ("mm", "error_mm")
ZERO = ("orbit_l", "orbit_r", "ear_canal_l", "ear_canal_r")
MADE_FROM = ("scan", "video")
MAX_LABEL_BYTES = 64  # the message's `head.shape`, "<name>@<version>"
MAX_VERSION = 999_999
#: What moves against the skull: a name with one of these before its first "_" is no point of a head shape.
MOVING = ("mouth", "chin", "tongue", "lid")
LEAST_POINTS = 4
FLAT_MM = 2.0  # points this near to one plane fit two poses alike

#: Points nearer to one line than this do not hold a head's turn about that line.
SPREAD_MM = 5.0
#: `from_video`: each point must be seen by two cameras at once in this many sets, so that no one bad set decides it.
LEAST_SETS = 10
#: `from_video`: one set in ten must be turned this far, in degrees, from the sets' middle direction. Far above what noise
#: alone turns a set, and enough that a point is seen by different cameras, from different sides.
LEAST_TURNED = 10.0
#: `from_video`: a spot this many of its errors from where the shape would be seen is left out, and counted.
FAR_OFF = 5.0
#: `from_video`: from this many errors on, a spot pulls no harder while the fit still looks for the far-off ones.
PULLS_LESS = 2.0
#: `from_video`: how well each place of the zero must be located, one standard deviation along its worst direction. All
#: four at 2 mm would leave the nod uncertain by 2 degrees on a head 57 mm from orbits to ear canals.
ZERO_WITHIN_MM = 2.0
_LEAST_SPREAD = 1 - math.cos(math.radians(2.0))  # lines all within 2 degrees of parallel give no place (calibration.py)
_ROUNDS = 50
_SETTLED_MM = 1e-6


class HeadShapeError(ValueError):
    """A shape, marks or sets that cannot be used. `key` names what is wrong, as `points[2].mm`."""

    def __init__(self, text: str, key: str):
        super().__init__(text)
        self.key = key


def _fail(key: str, why: str):
    raise HeadShapeError(f"{key}: {why}" if key else why, key)


def rotation(turn: float, nod: float, tilt: float) -> np.ndarray:
    """R = Ry(turn) Rx(-nod) Rz(tilt), degrees: turn positive to the animal's left, nod up, tilt toward its right
    shoulder. A point p of the shape is at R p + t."""
    a, b, c = np.radians([turn, -nod, tilt])
    y = np.array([[math.cos(a), 0, math.sin(a)], [0, 1, 0], [-math.sin(a), 0, math.cos(a)]])
    x = np.array([[1, 0, 0], [0, math.cos(b), -math.sin(b)], [0, math.sin(b), math.cos(b)]])
    z = np.array([[math.cos(c), -math.sin(c), 0], [math.sin(c), math.cos(c), 0], [0, 0, 1]])
    return y @ x @ z


# ---- The shape and its file -----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Point:
    name: str
    mm: tuple[float, float, float]
    error_mm: float  # one standard deviation along any axis


def _finite(value) -> bool:
    try:
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    except OverflowError:  # a whole number of hundreds of digits
        return False


def _plain(value, most: int) -> bool:
    """A name: 1 to `most` bytes of text with no control character."""
    if not isinstance(value, str):
        return False
    try:
        size = len(value.encode())
    except UnicodeEncodeError:
        return False
    return 0 < size <= most and not any(ord(c) < 0x20 or ord(c) == 0x7F for c in value)


def _check_label(name, version) -> None:
    if type(version) is not int or not 1 <= version <= MAX_VERSION:
        _fail("version", f"is not a whole number from 1 to {MAX_VERSION}")
    if not _plain(name, MAX_LABEL_BYTES - 1 - len(str(version))):
        _fail("name", f"is empty, holds a control character, or makes name@version longer than {MAX_LABEL_BYTES} bytes")


def _check_points(points) -> None:
    if not LEAST_POINTS <= len(points) <= MAX_KEYPOINTS:
        _fail("points", f"holds {len(points)}, not {LEAST_POINTS} to {MAX_KEYPOINTS}")
    seen = set()
    for i, p in enumerate(points):
        where = f"points[{i}]"
        if not _plain(p.name, MAX_NAME_BYTES):
            _fail(f"{where}.name", f"is not a name of 1 to {MAX_NAME_BYTES} bytes")
        if p.name.split("_")[0] in MOVING:
            _fail(f"{where}.name", f"{p.name} moves against the skull: no mouth, chin, tongue or lid in a head shape")
        if p.name in seen:
            _fail(f"{where}.name", f"{p.name} is there twice")
        seen.add(p.name)
        if len(p.mm) != 3 or not all(_finite(v) for v in p.mm):
            _fail(f"{where}.mm", "is not 3 numbers")
        if not (_finite(p.error_mm) and p.error_mm > 0):
            _fail(f"{where}.error_mm", "is not a number above 0")


def _flat(places: np.ndarray) -> bool:
    """Whether some plane through three of the points has all of them within FLAT_MM; also when all are on one line."""
    on_one_line = True
    for a, b, c in itertools.combinations(places, 3):
        normal = np.cross(b - a, c - a)
        length = np.linalg.norm(normal)
        if length <= 1e-6:  # these three are on one line, and fix no plane
            continue
        on_one_line = False
        if np.abs((places - a) @ (normal / length)).max() <= FLAT_MM:
            return True
    return on_one_line


@dataclass(frozen=True)
class Shape:
    """Made only of values that keep the contract's rules; raises HeadShapeError."""

    name: str
    version: int  # the shape's own, which the messages and files name it by
    made_from: str  # "scan" or "video"
    accepted_by_person: bool
    zero_error_deg: tuple[float, float, float]  # turn, nod, tilt: one standard deviation, from the zero's marks
    zero_error_mm: float  # of the origin, midway between the eyes: one standard deviation along any axis, from the eyes' points
    points: tuple[Point, ...]

    def __post_init__(self):
        _check_label(self.name, self.version)
        if self.made_from not in MADE_FROM:
            _fail("made_from", "is not scan or video")
        if type(self.accepted_by_person) is not bool:
            _fail("accepted_by_person", "is not true or false")
        errors = self.zero_error_deg
        if not (isinstance(errors, (tuple, list)) and len(errors) == 3 and all(_finite(v) and v > 0 for v in errors)):
            _fail("zero_error_deg", "is not 3 numbers above 0")
        object.__setattr__(self, "zero_error_deg", tuple(errors))
        if not (_finite(self.zero_error_mm) and self.zero_error_mm > 0):
            _fail("zero_error_mm", "is not a number above 0")
        _check_points(self.points)
        if _flat(self.places()):
            _fail("points", f"lie in one plane within {FLAT_MM:g} mm: such points fit two poses alike")

    @property
    def provisional(self) -> bool:
        return self.made_from == "video"

    @property
    def label(self) -> str:
        """What the signals message's table calls it (`head.shape`)."""
        return f"{self.name}@{self.version}"

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(p.name for p in self.points)

    def places(self) -> np.ndarray:
        return np.array([p.mm for p in self.points], float)

    @classmethod
    def load(cls, path: str | Path) -> Shape:
        """The shape in the file, for use. Refused when no person has accepted it."""
        found = cls.read(path)
        if not found.accepted_by_person:
            raise HeadShapeError(f"{path}: accepted_by_person: is false: a person accepts a head shape before use",
                                 "accepted_by_person")
        return found

    @classmethod
    def read(cls, path: str | Path) -> Shape:
        """The shape in the file, accepted or not: to look at it, or to accept it."""
        try:
            d = _document(Path(path), KEYS)
            points = _points(d["points"])
            if type(d["provisional"]) is not bool or d["provisional"] != (d["made_from"] == "video"):
                _fail("provisional", "is not true for a shape from video and false for one from a scan")
            return cls(d["name"], d["version"], d["made_from"], d["accepted_by_person"], d["zero_error_deg"],
                       d["zero_error_mm"], points)
        except HeadShapeError as e:
            raise HeadShapeError(f"{path}: {e}", e.key) from None


def file_text(shape: Shape) -> str:
    """The file: JSON, one line a point."""
    points = [json.dumps({"name": p.name, "mm": list(p.mm), "error_mm": p.error_mm}, allow_nan=False)
              for p in shape.points]
    return (f'{{"version": {shape.version}, "name": {json.dumps(shape.name)}, "made_from": "{shape.made_from}", '
            f'"provisional": {json.dumps(shape.provisional)}, '
            f'"accepted_by_person": {json.dumps(shape.accepted_by_person)},\n'
            f'"zero_error_deg": {json.dumps(list(shape.zero_error_deg))}, '
            f'"zero_error_mm": {json.dumps(shape.zero_error_mm)},\n"points": [\n  ' + ",\n  ".join(points) +
            "\n]}\n")


def accept(path: str | Path) -> Shape:
    """Marks the shape in the file as accepted. **A person's step**, taken after they looked at it: nothing here calls it."""
    found = replace(Shape.read(path), accepted_by_person=True)
    Path(path).write_text(file_text(found))
    return found


def _object(value, where: str, keys) -> dict:
    prefix = where + "." if where else ""
    if not isinstance(value, dict):
        _fail(where, "is not an object")
    for key in keys:
        if key not in value:
            _fail(prefix + key, "is missing")
    unknown = sorted(set(value) - set(keys), key=lambda k: k.encode(errors="surrogatepass"))
    if unknown:
        _fail(prefix + unknown[0], "is unknown")
    return value


def _document(path: Path, keys) -> dict:
    try:
        document = json.loads(path.read_bytes().decode())
    except (OSError, UnicodeDecodeError):
        _fail("", "cannot be read")
    except (ValueError, RecursionError):
        _fail("", "is not JSON")
    return _object(document, "", keys)


def _place(value, key: str) -> tuple[float, float, float]:
    if not (isinstance(value, list) and len(value) == 3 and all(_finite(v) for v in value)):
        _fail(key, "is not 3 numbers")
    return tuple(float(v) for v in value)


def _points(value) -> tuple[Point, ...]:
    if not isinstance(value, list):
        _fail("points", "is not a list")
    points = []
    for i, entry in enumerate(value):
        values = _object(entry, f"points[{i}]", POINT_KEYS)
        points.append(Point(values["name"], _place(values["mm"], f"points[{i}].mm"), values["error_mm"]))
    return tuple(points)


# ---- The frame ------------------------------------------------------------------------------------------------------


def _of(names, part: str, side: str) -> list[str]:
    """The names of a part on one side: `ear_l`, or the corners `eye_in_l` and `eye_out_l`."""
    return [n for n in names if n.startswith(part + "_") and n.endswith("_" + side)]


def _middles(places: dict[str, np.ndarray], part: str) -> tuple[np.ndarray, np.ndarray]:
    """The left and the right one's place: the middle of its points."""
    out = []
    for side in "lr":
        names = _of(places, part, side)
        if not names:
            _fail("points", f"hold no {part} on the {'left' if side == 'l' else 'right'}, as {part}_{side}: "
                            "the head's frame rests on it")
        out.append(np.mean([places[n] for n in names], axis=0))
    return tuple(out)


def _pairs(names) -> list[tuple[str, str]]:
    return [(n, n[:-1] + "r") for n in names if n.endswith("_l") and n[:-1] + "r" in names]


def _framed(zero: dict[str, np.ndarray], covariance: dict[str, np.ndarray], places: dict[str, np.ndarray],
            eye_error: float):
    """The head's frame from the four places of the zero, for a scan and for video alike: all angles are 0 when their
    plane is level and points at the screen. Gives the points' places in it, and one standard deviation of turn, nod and
    tilt, degrees, from the four places' covariances. Refuses a mirrored head and swapped sides."""
    for key in ZERO:
        places = places | {f"zero.{key}": zero[key]}
    left_eye, right_eye = _middles(places, "eye")
    left = zero["orbit_l"] - zero["orbit_r"] + zero["ear_canal_l"] - zero["ear_canal_r"]
    front = (zero["orbit_l"] + zero["orbit_r"] - zero["ear_canal_l"] - zero["ear_canal_r"]) / 2
    wide = np.linalg.norm(left)
    x = left / wide if wide > SPREAD_MM else left
    ahead = front - (front @ x) * x
    deep = np.linalg.norm(ahead)
    if not (wide > SPREAD_MM and deep > SPREAD_MM):
        _fail("zero", f"its four places lie within {SPREAD_MM:g} mm of one line")
    z = ahead / deep
    F = np.array([x, np.cross(z, x), z])
    held = {name: F @ (p - (left_eye + right_eye) / 2) for name, p in places.items()}
    _check_sides(held)
    # The eyes lie above the lower edges of their orbits. Left, right and front come from the names, so up follows from
    # them, and it points down in a mirrored scan, or when all of left and right is swapped.
    above = -(held["zero.orbit_l"][1] + held["zero.orbit_r"][1]) / 2
    around = {key: F @ covariance[key] @ F.T for key in ZERO}  # along the head's own axes
    if not above > 2 * max(eye_error, *(math.sqrt(around[key][1, 1]) for key in ("orbit_l", "orbit_r"))):
        _fail("points", f"the eyes lie {above:.1f} mm above the orbits' lower edges, not clearly above them: the head is "
                        "mirrored, or left and right, or orbits and ear canals, are swapped")
    # x turns by what moves `left` across itself, over its length; the nod by what lifts `front`, over its own.
    turn = nod = tilt = 0.0
    for key, to_left, to_front in zip(ZERO, (1, -1, 1, -1), (0.5, 0.5, -0.5, -0.5)):
        up, out = around[key][1, 1], around[key][2, 2]
        turn += out / wide**2
        tilt += up / wide**2
        nod += (to_front - to_left * float(front @ x) / wide) ** 2 * up / deep**2
    errors = tuple(max(round(math.degrees(math.sqrt(v)), 6), 1e-6) for v in (turn, nod, tilt))
    return held, errors


def _origin_error(errors: dict[str, float]) -> float:
    """How well the origin is known, midway between the eyes, each the middle of its points: from those points' own errors."""
    sides = [[errors[n] for n in _of(errors, "eye", side)] for side in "lr"]
    return max(round(math.sqrt(sum(sum(e**2 for e in side) / len(side) ** 2 for side in sides)) / 2, 6), 1e-6)


def _check_sides(places: dict[str, np.ndarray]) -> None:
    for left, right in _pairs(places):
        if not places[left][0] > places[right][0]:
            _fail(left, f"lies to the right of {right}: left and right are swapped")


def _rounded(place) -> tuple[float, float, float]:
    """A millionth of a mm, far below any error, so that every machine writes the same file; + 0.0 turns -0 into 0."""
    return tuple(round(float(v), 6) + 0.0 for v in place)


# ---- From a scan ----------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Marks:
    """Points a person marked on a scan, mm, in the scan's own frame, whatever that is."""

    name: str
    version: int
    points: tuple[Point, ...]
    zero: dict[str, tuple[tuple[float, float, float], float]]  # ZERO's places, each with its error, mm: the orbits' lower
    #: edges and the ear canals

    @classmethod
    def load(cls, path: str | Path) -> Marks:
        try:
            d = _document(Path(path), MARKS_KEYS)
            zero = {}
            for key, entry in _object(d["zero"], "zero", ZERO).items():
                values = _object(entry, f"zero.{key}", ZERO_KEYS)
                if not (_finite(values["error_mm"]) and values["error_mm"] > 0):
                    _fail(f"zero.{key}.error_mm", "is not a number above 0")
                zero[key] = (_place(values["mm"], f"zero.{key}.mm"), float(values["error_mm"]))
            return cls(d["name"], d["version"], _points(d["points"]), zero)
        except HeadShapeError as e:
            raise HeadShapeError(f"{path}: {e}", e.key) from None


def from_marks(marks: Marks) -> Shape:
    """The head shape of a scan's marks, not yet accepted. All angles are 0 when the plane through the orbits' lower edges
    and the ear canals is level and points at the screen. However the scan is turned or moved, the shape is the same; a
    mirrored scan, and left and right swapped, are refused."""
    _check_label(marks.name, marks.version)
    _check_points(marks.points)
    held, zero_error = _framed({key: np.array(marks.zero[key][0], float) for key in ZERO},
                               {key: marks.zero[key][1] ** 2 * np.eye(3) for key in ZERO},
                               {p.name: np.array(p.mm, float) for p in marks.points},
                               max((p.error_mm for p in marks.points if p.name.startswith("eye_")), default=0.0))
    return Shape(marks.name, marks.version, "scan", False, zero_error,
                 _origin_error({p.name: p.error_mm for p in marks.points}),
                 tuple(Point(p.name, _rounded(held[p.name]), float(p.error_mm)) for p in marks.points))


# ---- From video -----------------------------------------------------------------------------------------------------


class Spot(NamedTuple):
    """One point seen by one camera in one set: px, a pixel's center at an integer, and its standard deviation, px."""

    slot: int
    name: str
    x: float
    y: float
    sigma_px: float


class ZeroSpot(NamedTuple):
    """One place of the zero, as a person marked it in one camera's picture of set `set` (its place in the list of sets)."""

    set: int
    slot: int
    place: str  # one of ZERO
    x: float
    y: float
    sigma_px: float


class Learned(NamedTuple):
    """What `from_video` gives."""

    shape: Shape
    left_out: dict[str, int]  # for each point, how many of its spots were left out as far off
    sets_used: int


def _placed(shape: np.ndarray, seen: np.ndarray) -> tuple[np.ndarray, np.ndarray] | None:
    """R and t that lay `shape` on `seen` best (never mirrored), over the points both have. None for too few of them."""
    both = np.isfinite(shape[:, 0]) & np.isfinite(seen[:, 0])
    if both.sum() < LEAST_POINTS:
        return None
    a, b = shape[both], seen[both]
    a_mid, b_mid = a.mean(axis=0), b.mean(axis=0)
    if np.linalg.svd(a - a_mid, compute_uv=False)[1] / math.sqrt(len(a)) < SPREAD_MM:  # nearly on one line
        return None
    u, _, v = np.linalg.svd((b - b_mid).T @ (a - a_mid))
    R = u @ np.diag([1, 1, np.sign(np.linalg.det(u @ v))]) @ v
    return R, b_mid - R @ a_mid


def _middle(places: np.ndarray) -> np.ndarray:
    """The median over the first axis of what is there, which a few swapped points do not move; NaN where nothing is."""
    out = np.full(places.shape[1:], np.nan)
    there = np.isfinite(places[..., 0])
    for p in np.flatnonzero(there.any(axis=0)):
        out[p] = np.median(places[there[:, p], p], axis=0)
    return out


class _Seen:
    """Every spot of every set as arrays, and what the fit needs of them."""

    def __init__(self, sets, calibration: Calibration):
        self.calibration = calibration
        rows, taken, names = [], set(), {}
        for s, spots in enumerate(sets):
            for spot in spots:
                where = f"sets[{s}]"
                if type(spot.slot) is not int or not 0 <= spot.slot < SLOTS:
                    _fail(where, f"names no camera: slot {spot.slot}")
                if not all(_finite(v) for v in spot[2:]) or not spot.sigma_px > 0:
                    _fail(where, f"{spot.name} in slot {spot.slot} is not a pixel with an error above 0")
                if (s, spot.slot, spot.name) in taken:
                    _fail(where, f"{spot.name} is there twice in slot {spot.slot}")
                taken.add((s, spot.slot, spot.name))
                rows.append((s, spot.slot, names.setdefault(spot.name, len(names)), spot.x, spot.y, spot.sigma_px))
        if not rows:
            _fail("sets", "hold nothing seen")
        self.names, self.sets = tuple(names), len(sets)
        table = np.array(rows, float)
        self.set, self.slot, self.point = table[:, :3].astype(int).T
        self.pixel, self.sigma = table[:, 3:5], table[:, 5]
        self.given = np.arange(self.sets)  # each set's place in the list given

    def only(self, sets: np.ndarray, spots: np.ndarray | None = None) -> _Seen:
        """The sets marked, numbered anew, with the spots marked."""
        out = copy.copy(self)
        keep = sets[self.set] if spots is None else sets[self.set] & spots
        out.set = (np.cumsum(sets) - 1)[self.set[keep]]
        out.slot, out.point, out.pixel, out.sigma = (v[keep] for v in (self.slot, self.point, self.pixel, self.sigma))
        out.sets, out.given = int(sets.sum()), self.given[sets]
        return out

    def twice(self, spots: np.ndarray) -> np.ndarray:
        """(sets, points): whether two cameras or more saw the point at once, by the spots marked."""
        count = np.zeros((self.sets, len(self.names)), int)
        np.add.at(count, (self.set[spots], self.point[spots]), 1)
        return count >= 2

    def crossings(self) -> np.ndarray:
        """(sets, points, 3): where the lines of two or more cameras to a point meet, by their nearness; else NaN."""
        across, toward = np.zeros((self.sets, len(self.names), 3, 3)), np.zeros((self.sets, len(self.names), 3))
        lines = np.zeros((self.sets, len(self.names)))
        for s, slot, p, pixel in zip(self.set, self.slot, self.point, self.pixel):
            line = self.calibration.ray(int(slot), pixel)
            if line is None:
                continue
            d = line[1] - line[0]
            part = np.eye(3) - np.outer(d, d)
            across[s, p] += part
            toward[s, p] += part @ line[0]
            lines[s, p] += 1
        out = np.full(toward.shape, np.nan)
        good = (lines >= 2) & (np.linalg.eigvalsh(across)[..., 0] >= _LEAST_SPREAD)
        out[good] = np.linalg.solve(across[good], toward[good][..., None])[..., 0]
        return out

    def misfit(self, shape, R, t):
        """What is left over of every spot, over its sigma, with its derivatives by the point's place in the rig; and
        that place less the head's. None when a camera cannot see one."""
        turned = np.einsum("nij,nj->ni", R[self.set], shape[self.point])
        off, by = np.empty((len(self.set), 2)), np.empty((len(self.set), 2, 3))
        for slot in np.unique(self.slot):
            here = self.slot == slot
            pixels, by[here] = self.calibration.cameras[slot].sees_all(turned[here] + t[self.set[here]])
            off[here] = self.pixel[here] - pixels
        if not np.isfinite(off).all():
            return None
        return off / self.sigma[:, None], by / self.sigma[:, None, None], turned


def _start(seen: _Seen, crossings: np.ndarray):
    """A first shape, and each set's R and t onto it (None where it cannot be laid on): from the set with the most
    points, joined by the others, and their median until it settles."""
    order = np.argsort(-np.isfinite(crossings[..., 0]).sum(axis=1), kind="stable")
    shape = next((crossings[s] for s in order if _placed(crossings[s], crossings[s]) is not None), None)
    if shape is None:
        return None, []
    for _ in range(_ROUNDS):
        poses = [_placed(shape, c) for c in crossings]
        back = np.array([(c - pose[1]) @ pose[0] for c, pose in zip(crossings, poses) if pose is not None])
        last, shape = shape, _middle(back)
        same = np.array_equal(np.isfinite(last), np.isfinite(shape))
        if same and np.nanmax(np.abs(last - shape)) < 0.01:
            break
    return shape, poses


def _turned(rotations: np.ndarray) -> float:
    """How far, in degrees, one set in ten is turned from the sets' middle direction."""
    u, _, v = np.linalg.svd(rotations.sum(axis=0))
    middle = u @ np.diag([1, 1, np.sign(np.linalg.det(u @ v))]) @ v
    cosines = (np.einsum("nij,ij->n", rotations, middle) - 1) / 2
    return float(np.quantile(np.degrees(np.arccos(np.clip(cosines, -1, 1))), 0.9))


def _skew(v: np.ndarray) -> np.ndarray:
    x, y, z = np.moveaxis(v, -1, 0)
    o = np.zeros_like(x)
    return np.stack([np.stack([o, -z, y], -1), np.stack([z, o, -x], -1), np.stack([-y, x, o], -1)], -2)


def _small_turn(w: np.ndarray) -> np.ndarray:
    """The rotations by the vectors `w`, radians (Rodrigues' formula)."""
    angle = np.linalg.norm(w, axis=-1)[..., None, None]
    k = _skew(w)
    return np.eye(3) + np.sinc(angle / np.pi) * k + 0.5 * np.sinc(angle / (2 * np.pi)) ** 2 * (k @ k)


def _cost(off: np.ndarray, pulls_less: float) -> float:
    """The sum of squares, but only growing in line with the distance beyond `pulls_less` (Huber's)."""
    far = np.linalg.norm(off, axis=1)
    near = np.minimum(far, pulls_less)
    return float((near * (2 * far - near)).sum())


def _fit(seen: _Seen, shape: np.ndarray, R: np.ndarray, t: np.ndarray, pulls_less: float = math.inf):
    """The shape and every set's pose together, by least squares of the pixels' distances (Gauss and Newton's rounds, the
    poses worked out of the equations). Gives the shape, R, t, each point's error, one standard deviation along an
    axis, and each set's covariance of its small turn and shift, both times the misfit where that is above 1.
    The frame is free: six directions change nothing, and no step goes there."""
    n, points = len(seen.set), len(shape)
    at = seen.misfit(shape, R, t)
    if at is None:
        _fail("sets", "do not fit one head: a camera would have to see a point behind it")
    for _ in range(_ROUNDS):
        off, by, turned = at
        cost = _cost(off, pulls_less)
        far = np.linalg.norm(off, axis=1)
        weight = np.sqrt(np.minimum(1.0, pulls_less / np.maximum(far, 1e-12)))
        off, by = off * weight[:, None], by * weight[:, None, None]
        by_point = by @ R[seen.set]
        by_pose = np.concatenate([-by @ _skew(turned), by], axis=2)
        near = np.zeros((points, 3, 3))
        poses = np.zeros((seen.sets, 6, 6))
        cross = np.zeros((seen.sets, points, 3, 6))
        toward, toward_pose = np.zeros((points, 3)), np.zeros((seen.sets, 6))
        np.add.at(near, seen.point, np.einsum("nki,nkj->nij", by_point, by_point))
        np.add.at(poses, seen.set, np.einsum("nki,nkj->nij", by_pose, by_pose))
        np.add.at(cross, (seen.set, seen.point), np.einsum("nki,nkj->nij", by_point, by_pose))
        np.add.at(toward, seen.point, np.einsum("nki,nk->ni", by_point, off))
        np.add.at(toward_pose, seen.set, np.einsum("nki,nk->ni", by_pose, off))
        cross = cross.reshape(seen.sets, 3 * points, 6)
        inverse = np.linalg.inv(poses)
        carried = cross @ inverse
        reduced = -np.einsum("sik,sjk->ij", carried, cross)
        for p in range(points):
            reduced[3 * p : 3 * p + 3, 3 * p : 3 * p + 3] += near[p]
        values, vectors = np.linalg.eigh(reduced)
        values, vectors = values[6:], vectors[:, 6:]  # the six smallest: the frame's
        if not values[0] > 1e-9 * values[-1]:
            _fail("sets", "do not fix every point: sets that show the head from more sides are missing")
        covariance = (vectors / values) @ vectors.T
        step = covariance @ (toward.ravel() - np.einsum("sik,sk->i", carried, toward_pose))
        pose_step = np.einsum("sij,sj->si", inverse, toward_pose - np.einsum("sik,i->sk", cross, step))
        share, better = 1.0, None
        while share > 1e-3:
            tried = (shape + share * step.reshape(points, 3), _small_turn(share * pose_step[:, :3]) @ R,
                     t + share * pose_step[:, 3:])
            better = seen.misfit(*tried)
            if better is not None and _cost(better[0], pulls_less) <= cost * (1 + 1e-12):
                break
            share, better = share / 2, None
        if better is None:  # no step is better: it has settled, or it never will
            if np.abs(step).max() > 1000 * _SETTLED_MM:
                _fail("sets", "do not settle on one head")
            break
        (shape, R, t), at = tried, better
        if np.abs(share * step).max() <= _SETTLED_MM:
            break
    else:
        _fail("sets", f"do not settle on one head in {_ROUNDS} rounds")
    free = 2 * n - 3 * points - 6 * seen.sets + 6
    misfit = math.sqrt(float((at[0] ** 2).sum()) / free) if free > 0 else 1.0
    error = np.sqrt(np.diag(covariance).reshape(points, 3).mean(axis=1)) * max(1.0, misfit)
    return shape, R, t, error, inverse * max(1.0, misfit) ** 2


def _enough(seen: _Seen, spots: np.ndarray) -> np.ndarray:
    """The sets that still show LEAST_POINTS points to two cameras at once, by the spots marked."""
    return seen.twice(spots).sum(axis=1) >= LEAST_POINTS


def _rarely(seen: _Seen, spots: np.ndarray, sets: np.ndarray) -> list[str]:
    """What is missing for each point that two cameras saw at once too seldom."""
    often = seen.twice(spots)[sets].sum(axis=0)
    return [f"{name} seen by two cameras at once in {LEAST_SETS} sets (it is in {count})"
            for name, count in zip(seen.names, often) if count < LEAST_SETS]


def _fit_without_far_off(seen: _Seen, shape, R, t):
    """`_fit`, with every spot more than FAR_OFF of its errors from the fit left out: first a fit that far-off spots pull
    but little, then one without them, until the same ones stay out. Gives the sets used, the spots used, and the fit."""
    shape, R, t, *_ = _fit(seen, shape, R, t, PULLS_LESS)
    sets, kept = np.ones(seen.sets, bool), None
    for _ in range(_ROUNDS):
        at = seen.misfit(shape, R, t)
        if at is None:
            _fail("sets", "do not fit one head: a camera would have to see a point behind it")
        near = np.linalg.norm(at[0], axis=1) <= FAR_OFF
        sets = _enough(seen, near)
        if missing := _rarely(seen, near, sets):
            _fail("sets", "missing, once far-off points are left out: " + "; ".join(missing))
        if kept is not None and np.array_equal(near, kept):
            return sets, near, found
        kept = near
        found = _fit(seen.only(sets, near), shape, R[sets], t[sets])
        shape = found[0]
        R, t = R.copy(), t.copy()
        R[sets], t[sets] = found[1], found[2]
    _fail("sets", "do not settle on which points are far off")


def _check_zero(zero, sets: int) -> None:
    taken = set()
    for i, spot in enumerate(zero):
        where = f"zero[{i}]"
        if spot.place not in ZERO:
            _fail(where, f"{spot.place} is not one of {', '.join(ZERO)}")
        if type(spot.set) is not int or not 0 <= spot.set < sets:
            _fail(where, f"{spot.place} is marked in set {spot.set}, which is not among the sets")
        if type(spot.slot) is not int or not 0 <= spot.slot < SLOTS:
            _fail(where, f"{spot.place} is marked in no camera: slot {spot.slot}")
        if not all(_finite(v) for v in spot[3:]) or not spot.sigma_px > 0:
            _fail(where, f"{spot.place} is not a pixel with an error above 0")
        if spot[:3] in taken:
            _fail(where, f"{spot.place} is marked twice in one picture")
        taken.add(spot[:3])
    for place in ZERO:
        if not any(spot.place == place for spot in zero):
            _fail(f"zero.{place}", "is not marked in any picture: the head's zero rests on it")


def _located(place: str, spots: list[tuple[int, ZeroSpot]], calibration: Calibration, R, t, poses):
    """Where a place of the zero is on the head, from its marks in several poses or cameras: least squares of the pixels'
    distances with the head's places known, each mark's error widened by its set's `poses` covariance. Each of `spots`
    begins with its set's number in R and t. Gives the place, its covariance, and what is left of each mark, in errors."""
    where = f"zero.{place}"
    across, toward = np.zeros((3, 3)), np.zeros(3)
    for s, spot in spots:
        line = calibration.ray(spot.slot, (spot.x, spot.y))
        if line is None:
            _fail(where, f"its mark in set {spot.set}, slot {spot.slot}, lies where the camera sees nothing")
        d = R[s].T @ (line[1] - line[0])
        part = np.eye(3) - np.outer(d, d)
        across += part
        toward += part @ R[s].T @ (line[0] - t[s])
    more = "mark it in pictures of clearly different head directions, or in two cameras at one moment"
    if not spots or np.linalg.eigvalsh(across)[0] < _LEAST_SPREAD:
        _fail(where, f"cannot be located: its {len(spots)} usable marks see it along nearly one line; {more}")
    at = np.linalg.solve(across, toward)
    for _ in range(_ROUNDS):
        normal, down, left = np.zeros((3, 3)), np.zeros(3), []
        for s, spot in spots:
            seen = calibration.cameras[spot.slot].sees(R[s] @ at + t[s])
            if seen is None:
                _fail(where, f"cannot be located: its marks put it behind a camera; {more}")
            by_pose = np.hstack([-seen[1] @ _skew(R[s] @ at), seen[1]])
            weight = np.linalg.inv(spot.sigma_px**2 * np.eye(2) + by_pose @ poses[s] @ by_pose.T)
            by, off = seen[1] @ R[s], np.array([spot.x, spot.y]) - seen[0]
            normal += by.T @ weight @ by
            down += by.T @ weight @ off
            left.append(math.sqrt(off @ weight @ off))
        step = np.linalg.solve(normal, down)
        at = at + step
        if np.abs(step).max() <= _SETTLED_MM:
            return at, np.linalg.inv(normal), left
    _fail(where, f"cannot be located: its marks do not settle on one place; {more}")


def _locate_zero(zero, given: np.ndarray, calibration: Calibration, R, t, poses):
    """The four places on the head, and their covariances, times the marks' common misfit where that is above 1."""
    number = {int(g): s for s, g in enumerate(given)}
    found = {}
    for place in ZERO:
        spots = [(number[spot.set], spot) for spot in zero if spot.place == place and spot.set in number]
        found[place] = (*_located(place, spots, calibration, R, t, poses), spots)
    for place, (_, _, left, spots) in found.items():
        worst = int(np.argmax(left))
        if left[worst] > FAR_OFF:
            _fail(f"zero.{place}", f"its marks do not agree: the one in set {spots[worst][1].set}, slot "
                                   f"{spots[worst][1].slot}, lies {left[worst]:.0f} errors from where all put it")
    left = np.concatenate([left for _, _, left, _ in found.values()])
    misfit = max(1.0, math.sqrt((left**2).sum() / (2 * len(left) - 3 * len(ZERO))))
    for place, (_, covariance, _, spots) in found.items():
        error = misfit * math.sqrt(np.linalg.eigvalsh(covariance)[-1])
        if error > ZERO_WITHIN_MM:
            _fail(f"zero.{place}", f"is located to {error:.1f} mm only, by {len(spots)} usable marks, and "
                                   f"{ZERO_WITHIN_MM:g} mm is needed: mark it in more pictures, of clearly different head directions")
    return {p: f[0] for p, f in found.items()}, {p: f[1] * misfit**2 for p, f in found.items()}


def from_video(sets, calibration: Calibration, zero, *, name: str, version: int) -> Learned:
    """The head shape that best explains many sets, each a list of `Spot`s: provisional, and not yet accepted. Its size
    comes from the calibration, and its zero from `zero`, the `ZeroSpot`s a person marked in some of the same sets: the
    frame is then built as `from_marks` builds it. Spots far off the fit are left out, and counted."""
    _check_label(name, version)
    _check_zero(zero, len(sets))
    every = _Seen(sets, calibration)
    _check_points([Point(n, (0.0, 0.0, 0.0), 1.0) for n in every.names])
    shape, poses = _start(every, every.crossings())
    usable = np.array([pose is not None for pose in poses], bool)
    if not usable.any():
        _fail("sets", f"no set shows {LEAST_POINTS} points to two cameras at once: such sets are missing")
    missing = _rarely(every, np.ones(len(every.set), bool), usable)
    R, t = (np.array([pose[k] for pose in poses if pose is not None]) for k in (0, 1))
    turned = _turned(R)
    if turned < LEAST_TURNED:
        missing.append(f"sets with the head turned: one in ten must be {LEAST_TURNED:g} degrees or more from the middle "
                       f"direction, and these reach {turned:.1f}")
    if missing:
        _fail("sets", "missing: " + "; ".join(missing))
    seen = every.only(usable)
    used, near, (shape, R, t, error, poses) = _fit_without_far_off(seen, shape, R, t)

    places, errors = dict(zip(seen.names, shape)), dict(zip(seen.names, error))
    marked, covariance = _locate_zero(zero, seen.given[used], calibration, R, t, poses)
    held, zero_error = _framed(marked, covariance, places,
                               max((e for n, e in errors.items() if n.startswith("eye_")), default=0.0))
    left_out = np.bincount(seen.point[~near], minlength=len(seen.names))
    return Learned(Shape(name, version, "video", False, zero_error, _origin_error(errors),
                         tuple(Point(n, _rounded(held[n]), float(errors[n])) for n in seen.names)),
                   {n: int(count) for n, count in zip(seen.names, left_out)}, int(used.sum()))
