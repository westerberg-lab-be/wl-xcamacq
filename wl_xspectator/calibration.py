"""One calibration for all cameras (`docs/contracts/calibration.md`): the file, and 3D points from it. The reference
reading, which `include/xspectator/calibration.hpp` is held to.

- `Calibration.load(path, rig)` reads a file and refuses one that is not of this rig, by name.
- `project`, `ray`, `triangulate` and `meet_screen` answer with None where C++ gives false: never with a rough number.
- `PairPoints` gives the pairs' 3D points of the signals message.
- `file_text(calibration)` writes the file.

The frame is the rig's (the head tracking design's §4): x to the animal's left, y up, z from the animal to the screen, mm,
right-handed. A camera's own is x right in its picture, y down, z away from it. Plain and slow on purpose: a judge.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import math
import re
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple

import numpy as np

from wl_xspectator.message import SLOTS, Status, Table
from wl_xspectator.rig import MAX_SIDE, ROLES, Rig

VERSION = 1
MAX_SERIAL_BYTES = 64
LENS = ("fx", "fy", "cx", "cy", "k1", "k2", "p1", "p2", "k3")
CAMERA_KEYS = ("slot", "role", "serial", "width_px", "height_px", *LENS, "R", "t", "rms_px")
FRAME_ERRORS = ("place_error_mm", "direction_error_deg")
KEYS = ("version", "id", "made", "cameras", "screen", *FRAME_ERRORS)

# The same limits as C++'s (calibration.hpp, where each has its reason).
ROTATION_OFF = 1e-6
SCREEN_OFF_MM = 5.0
SETTLED_PX = 1e-6
SETTLED_MM = 1e-6
ROUNDS = 20
LEAST_SINE = math.sin(math.radians(2.0))
PAIR_ERROR_PX = 1.0


class CalibrationError(ValueError):
    """A calibration that cannot be used. `key` names what is wrong with it, as `cameras[2].serial`."""

    def __init__(self, text: str, key: str):
        super().__init__(text)
        self.key = key


def _fail(key: str, why: str):
    raise CalibrationError(f"{key}: {why}", key)


class Seen(NamedTuple):
    """Where one camera saw a point: px, a pixel's center at an integer, and its one standard deviation in px."""

    slot: int
    x: float
    y: float
    sigma_px: float


@dataclass(frozen=True)
class Camera:
    role: str
    serial: str  # "" in simulation
    width_px: int
    height_px: int
    fx: float
    fy: float
    cx: float
    cy: float
    k1: float
    k2: float
    p1: float
    p2: float
    k3: float
    R: tuple[tuple[float, float, float], ...]  # x_camera = R x_rig + t
    t: tuple[float, float, float]
    rms_px: float

    def matrix(self) -> np.ndarray:
        return np.array(self.R, float)

    def center(self) -> np.ndarray:
        return -self.matrix().T @ np.array(self.t, float)

    def fold(self) -> float:
        """The squared distance from the axis (at depth 1) where the lens model turns back on itself: from there on two
        lines share a pixel. The first root above 0 of 1 + 3 k1 s + 5 k2 s^2 + 7 k3 s^3; infinite with none."""
        roots = np.roots([7 * self.k3, 5 * self.k2, 3 * self.k1, 1.0])
        real = [float(r.real) for r in roots if abs(r.imag) < 1e-9 * (1 + abs(r)) and r.real > 0]
        return min(real, default=math.inf)

    def bent(self, x: float, y: float) -> tuple[np.ndarray, np.ndarray]:
        """The lens: the place at depth 1 that (x, y) is seen at, and its derivatives by x and y."""
        s = x * x + y * y
        radial = 1 + s * (self.k1 + s * (self.k2 + s * self.k3))
        slope = self.k1 + s * (2 * self.k2 + s * 3 * self.k3)
        p1, p2 = self.p1, self.p2
        place = np.array([x * radial + 2 * p1 * x * y + p2 * (s + 2 * x * x),
                          y * radial + p1 * (s + 2 * y * y) + 2 * p2 * x * y])
        across = 2 * x * y * slope + 2 * p1 * x + 2 * p2 * y
        by = np.array([[radial + 2 * x * x * slope + 2 * p1 * y + 6 * p2 * x, across],
                       [across, radial + 2 * y * y * slope + 6 * p1 * y + 2 * p2 * x]])
        return place, by

    def sees(self, point: np.ndarray) -> tuple[np.ndarray, np.ndarray] | None:
        """The pixel a point of the rig's frame is seen at, and its derivatives by the point's x, y and z."""
        R = self.matrix()
        x, y, z = R @ point + np.array(self.t, float)
        if not z > 0:
            return None
        u, v = x / z, y / z
        if not u * u + v * v < self.fold():
            return None
        place, by = self.bent(u, v)
        if not np.linalg.det(by) > 0:
            return None
        flat = np.array([R[0] - u * R[2], R[1] - v * R[2]]) / z
        f = np.array([self.fx, self.fy])
        return f * place + np.array([self.cx, self.cy]), f[:, None] * (by @ flat)

    def sees_all(self, points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """`sees` for (n, 3) points at once: (n, 2) pixels and (n, 2, 3) derivatives, NaN where `sees` has no answer."""
        R = self.matrix()
        x, y, z = R @ points.T + np.array(self.t, float)[:, None]
        with np.errstate(divide="ignore", invalid="ignore"):
            u, v = x / z, y / z
        good = (z > 0) & (u * u + v * v < self.fold())
        u, v, z = (np.where(good, value, np.nan) for value in (u, v, z))
        place, by = self.bent(u, v)
        turns = by[0, 0] * by[1, 1] - by[0, 1] * by[1, 0]
        flat = np.stack([R[0] - u[:, None] * R[2], R[1] - v[:, None] * R[2]], axis=1) / z[:, None, None]
        f = np.array([self.fx, self.fy])
        pixels = f * place.T + np.array([self.cx, self.cy])
        pixels[~(turns > 0)] = np.nan
        return pixels, f[:, None] * (np.moveaxis(by, 2, 0) @ flat)

    def direction(self, x: float, y: float) -> np.ndarray | None:
        """The unit direction, in the rig's frame, of what is seen at pixel (x, y)."""
        if not (math.isfinite(x) and math.isfinite(y)):
            return None
        want = np.array([(x - self.cx) / self.fx, (y - self.cy) / self.fy])
        at = want.copy()
        for _ in range(ROUNDS):
            place, by = self.bent(*at)
            off = place - want
            if not np.all(np.isfinite(off)):
                return None
            if math.hypot(off[0] * self.fx, off[1] * self.fy) <= SETTLED_PX:
                if not (at @ at < self.fold() and np.linalg.det(by) > 0):
                    return None
                d = self.matrix().T @ np.array([at[0], at[1], 1.0])
                return d / np.linalg.norm(d)
            if np.linalg.det(by) == 0:
                return None
            at = at - np.linalg.solve(by, off)
        return None


def _finite(value) -> bool:
    try:
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    except OverflowError:  # a whole number of hundreds of digits
        return False


def _check_text(key: str, value, most: int) -> None:
    if not isinstance(value, str):
        _fail(key, "is not text")
    try:
        size = len(value.encode())
    except UnicodeEncodeError:
        _fail(key, "is not text")
    if size > most or any(ord(c) < 0x20 or ord(c) == 0x7F for c in value):
        _fail(key, f"is above {most} bytes or holds a control character")


def _check_camera(where: str, c: Camera) -> None:
    if c.role not in ROLES:
        _fail(f"{where}.role", "is not " + ", ".join(ROLES[:-1]) + f" or {ROLES[-1]}")
    _check_text(f"{where}.serial", c.serial, MAX_SERIAL_BYTES)
    for key in ("width_px", "height_px"):
        side = getattr(c, key)
        if type(side) is not int or not 0 < side <= MAX_SIDE:
            _fail(f"{where}.{key}", f"is not a whole number from 1 to {MAX_SIDE}")
    for key in LENS:
        if not _finite(getattr(c, key)):
            _fail(f"{where}.{key}", "is not a number")
    for key in ("fx", "fy"):
        if not getattr(c, key) > 0:
            _fail(f"{where}.{key}", "is not above 0")
    R = c.matrix()
    if R.shape != (3, 3) or not np.all(np.isfinite(R)):
        _fail(f"{where}.R", "is not 3 rows of 3 numbers")
    if np.linalg.det(R) < 0:
        _fail(f"{where}.R", "is mirrored: its determinant is below 0, not +1")
    if not np.all(np.abs(R @ R.T - np.eye(3)) <= ROTATION_OFF):
        _fail(f"{where}.R", "is not a rotation: its determinant is not +1, or its rows are not at right angles")
    if len(c.t) != 3 or not all(_finite(v) for v in c.t):
        _fail(f"{where}.t", "is not 3 numbers")
    if not (_finite(c.rms_px) and c.rms_px >= 0):
        _fail(f"{where}.rms_px", "is not 0 or above")


@dataclass(frozen=True)
class Calibration:
    """All cameras in one frame. Made only of values that keep the contract's rules; raises CalibrationError."""

    made: str  # YYYY-MM-DD
    cameras: tuple[Camera, ...]  # slot k at index k
    screen: tuple[tuple[float, float, float], ...]  # corners as the animal sees it: top left, top right, bottom
    #: right, bottom left
    place_error_mm: tuple[float, float, float]  # along x, y and z: one standard deviation of where the frame puts a head at
    #: the usual place, the same in every set
    direction_error_deg: tuple[float, float, float]  # and about x, y and z: of how it turns a head there
    id: str = field(init=False)
    _screen: tuple[np.ndarray, np.ndarray, np.ndarray] = field(init=False, repr=False, compare=False)

    def __post_init__(self):
        day = self.made
        try:
            if not (isinstance(day, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", day)):
                raise ValueError
            datetime.date.fromisoformat(day)
        except ValueError:
            _fail("made", "is not a day, YYYY-MM-DD")
        if len(self.cameras) != SLOTS:
            _fail("cameras", f"holds {len(self.cameras)}, not {SLOTS}")
        for k, camera in enumerate(self.cameras):
            _check_camera(f"cameras[{k}]", camera)
            if camera.role in [c.role for c in self.cameras[:k]]:
                _fail(f"cameras[{k}].role", f"{camera.role} is another camera's too")
        object.__setattr__(self, "_screen", self._framed())
        for key in FRAME_ERRORS:
            errors = getattr(self, key)
            if not (isinstance(errors, tuple) and len(errors) == 3 and all(_finite(v) and v > 0 for v in errors)):
                _fail(key, "is not 3 numbers above 0")
        object.__setattr__(self, "id", hashlib.sha256(canonical_text(self).encode()).hexdigest()[:16])

    def _framed(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """The screen's center, and its unit directions to the animal's right and up."""
        corners = np.array(self.screen, float)
        if corners.shape != (4, 3) or not np.all(np.isfinite(corners)):
            _fail("screen", "is not 4 corners of 3 numbers")
        center = corners.mean(axis=0)
        right = (corners[1] - corners[0] + corners[2] - corners[3]) / 2
        up = (corners[0] - corners[3] + corners[1] - corners[2]) / 2
        width = np.linalg.norm(right)
        if not width > SCREEN_OFF_MM:
            _fail("screen", "has no width")
        right = right / width
        up = up - (up @ right) * right
        height = np.linalg.norm(up)
        if not height > SCREEN_OFF_MM:
            _fail("screen", "has no height")
        up = up / height
        for corner, (r, u) in zip(corners, ((-1, 1), (1, 1), (1, -1), (-1, -1))):
            if not np.linalg.norm(corner - (center + r * width / 2 * right + u * height / 2 * up)) <= SCREEN_OFF_MM:
                _fail("screen", f"is not a flat rectangle within {SCREEN_OFF_MM:g} mm")
        # The animal looks along +z, its left is +x, up is +y. A mirrored or turned list of corners fails one of these.
        if not (right[0] < 0 and up[1] > 0 and np.cross(right, up) @ center < 0):
            _fail("screen", "does not start at the top left and go right, as the animal sees it")
        return center, right, up

    @classmethod
    def load(cls, path: str | Path, rig: Rig) -> Calibration:
        """The calibration in the file, if it is `rig`'s: each slot's role, serial and picture size."""
        try:
            found = _parsed(Path(path))
            check_rig(found, rig)
        except CalibrationError as e:
            raise CalibrationError(f"{path}: {e}", e.key) from None
        return found

    def project(self, slot: int, point) -> tuple[float, float] | None:
        """Where camera `slot` sees a point, px; also outside its picture. None behind it or past its lens model."""
        if slot not in range(SLOTS):
            return None
        seen = self.cameras[slot].sees(np.array(point, float))
        if seen is None or not np.all(np.isfinite(seen[0])):
            return None
        return float(seen[0][0]), float(seen[0][1])

    def ray(self, slot: int, pixel) -> tuple[np.ndarray, np.ndarray] | None:
        """The line seen at a pixel: from the camera's center to the point 1 mm along it."""
        if slot not in range(SLOTS):
            return None
        d = self.cameras[slot].direction(*pixel)
        if d is None:
            return None
        center = self.cameras[slot].center()
        return center, center + d

    def triangulate(self, seen) -> tuple[np.ndarray, np.ndarray] | None:
        """The point that fits every line best, and one standard deviation of it along x, y and z."""
        found = self.triangulate_misfit(seen)
        return None if found is None else found[:2]

    def triangulate_misfit(self, seen) -> tuple[np.ndarray, np.ndarray, float] | None:
        """`triangulate`, and the misfit: how far the lines miss each other, in their own errors."""
        if not 2 <= len(seen) <= SLOTS or len({s.slot for s in seen}) != len(seen):
            return None
        directions, centers = [], []
        for s in seen:
            line = self.ray(s.slot, (s.x, s.y))
            if line is None or not (math.isfinite(s.sigma_px) and s.sigma_px > 0):
                return None
            directions.append(line[1] - line[0])
            centers.append(line[0])
        if not max(np.linalg.norm(np.cross(a, b)) for a in directions for b in directions) >= LEAST_SINE:
            return None
        across = [np.eye(3) - np.outer(d, d) for d in directions]  # to start: nearest to the lines, all alike
        point = np.linalg.solve(sum(across), sum(a @ c for a, c in zip(across, centers)))
        for _ in range(ROUNDS):
            fit = self._misfit(seen, point)
            if fit is None:
                return None
            normal, toward, _ = fit
            step = np.linalg.solve(normal, toward)
            point = point + step
            if np.linalg.norm(step) <= SETTLED_MM:
                break
        else:
            return None
        fit = self._misfit(seen, point)
        if fit is None:
            return None
        normal, _, squares = fit
        misfit = math.sqrt(squares / (2 * len(seen) - 3))
        error = np.sqrt(np.diag(np.linalg.inv(normal))) * max(1.0, misfit)
        return (point, error, misfit) if np.all(np.isfinite(point)) and np.all(np.isfinite(error)) else None

    def _misfit(self, seen, point):
        """The fit's matrix, the way down, and the sum of squares of what is left, each px over its sigma."""
        normal, toward, squares = np.zeros((3, 3)), np.zeros(3), 0.0
        for s in seen:
            at = self.cameras[s.slot].sees(point)
            if at is None:
                return None
            off, by = (np.array([s.x, s.y]) - at[0]) / s.sigma_px, at[1] / s.sigma_px
            normal += by.T @ by
            toward += by.T @ off
            squares += float(off @ off)
        return normal, toward, squares

    def meet_screen(self, start, to) -> tuple[float, float] | None:
        """Where the line from `start` through `to` meets the screen's plane ahead, mm from the screen's center: x to the
        animal's right, y up; also outside the screen."""
        start, to = np.array(start, float), np.array(to, float)
        center, right, up = self._screen
        out = np.cross(up, right)  # away from the animal
        along = to - start
        length = np.linalg.norm(along)
        if not (math.isfinite(length) and length > 0):
            return None
        toward = float(along @ out) / length
        if abs(toward) < 1e-9:  # along the screen
            return None
        far = float((center - start) @ out) / toward
        if not far > 0:
            return None
        at = start + along / length * far - center
        x, y = float(at @ right), float(at @ up)
        return (x, y) if math.isfinite(x) and math.isfinite(y) else None


def _hex(value: float) -> str:
    return struct.pack(">d", float(value) + 0.0).hex()  # + 0.0: a -0 is written as 0


def canonical_text(c: Calibration) -> str:
    """The text `id` is taken of (the contract's "The id")."""
    lines = ["calibration 1", f"made {c.made}"]
    for k, camera in enumerate(c.cameras):
        lines += [f"camera {k}", f"role {camera.role}", f"serial {camera.serial}", f"width_px {camera.width_px}",
                  f"height_px {camera.height_px}"]
        lines += [f"{key} {_hex(getattr(camera, key))}" for key in LENS]
        lines += ["R " + " ".join(_hex(v) for row in camera.R for v in row), "t " + " ".join(map(_hex, camera.t)),
                  f"rms_px {_hex(camera.rms_px)}"]
    lines.append("screen " + " ".join(_hex(v) for corner in c.screen for v in corner))
    lines += [f"{key} " + " ".join(map(_hex, getattr(c, key))) for key in FRAME_ERRORS]
    return "".join(line + "\n" for line in lines)


def file_text(c: Calibration) -> str:
    """The file: JSON, one line a camera."""
    cameras = []
    for k, camera in enumerate(c.cameras):
        values = {"slot": k} | {key: getattr(camera, key) for key in CAMERA_KEYS[1:]}
        cameras.append("  " + json.dumps(values, allow_nan=False))
    return (f'{{"version": {VERSION}, "id": "{c.id}", "made": "{c.made}",\n"cameras": [\n' + ",\n".join(cameras) +
            '\n],\n"screen": ' + json.dumps(c.screen, allow_nan=False) +
            "".join(f',\n"{key}": {json.dumps(getattr(c, key), allow_nan=False)}' for key in FRAME_ERRORS) + "}\n")


# ---- Reading the file -----------------------------------------------------------------------------------------------


def _keys(value, where: str, keys) -> dict:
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


def _triple(key: str, value) -> tuple[float, float, float]:
    if not (isinstance(value, list) and len(value) == 3 and all(_finite(v) for v in value)):
        _fail(key, "is not 3 numbers")
    return tuple(float(v) for v in value)


def _triples(key: str, value, count: int) -> tuple:
    if not isinstance(value, list) or len(value) != count:
        _fail(key, f"is not a list that holds {count}")
    return tuple(_triple(key, v) for v in value)


def _number(where: str, values: dict, key: str) -> float:
    if not _finite(values[key]):
        _fail(f"{where}.{key}", "is not a number")
    return float(values[key])


def _parsed(path: Path) -> Calibration:
    try:
        document = json.loads(path.read_bytes().decode())
    except (OSError, UnicodeDecodeError):
        raise CalibrationError("cannot be read", "") from None
    except (ValueError, RecursionError):  # not JSON, or a whole number too long to read
        raise CalibrationError("is not JSON", "") from None
    if not isinstance(document, dict):
        raise CalibrationError("is not an object", "")
    if "version" in document and (type(document["version"]) is not int or document["version"] != VERSION):
        _fail("version", f"is not {VERSION}")
    _keys(document, "", KEYS)
    if not isinstance(document["cameras"], list) or len(document["cameras"]) != SLOTS:
        _fail("cameras", f"is not a list that holds {SLOTS}")
    cameras = []
    for k, entry in enumerate(document["cameras"]):
        where = f"cameras[{k}]"
        values = _keys(entry, where, CAMERA_KEYS)
        if type(values["slot"]) is not int or values["slot"] != k:
            _fail(f"{where}.slot", f"is not {k}: slot k is the list's k-th")
        cameras.append(Camera(values["role"], values["serial"], values["width_px"], values["height_px"],
                              *(_number(where, values, key) for key in LENS), _triples(f"{where}.R", values["R"], 3),
                              _triple(f"{where}.t", values["t"]), _number(where, values, "rms_px")))
    found = Calibration(document["made"], tuple(cameras), _triples("screen", document["screen"], 4),
                        *(_triple(key, document[key]) for key in FRAME_ERRORS))
    if document["id"] != found.id:
        _fail("id", f"is not {found.id}, the id of what the file holds: it was changed after it was made")
    return found


def check_rig(found: Calibration, rig: Rig) -> None:
    """Refuses a calibration that is not `rig`'s."""
    for k, (camera, slot) in enumerate(zip(found.cameras, rig.slots, strict=True)):
        for key, here in (("role", slot.role), ("serial", slot.serial), ("width_px", slot.camera.width_px),
                          ("height_px", slot.camera.height_px)):
            if getattr(camera, key) != here:
                _fail(f"cameras[{k}].{key}",
                      f"is '{getattr(camera, key)}', but this rig's is '{here}': the calibration is another rig's")


# ---- The pairs' 3D points -------------------------------------------------------------------------------------------


class PairPoints:
    """The pairs' 3D points of the signals message, from the keypoints of both cameras. Without a calibration, NaN."""

    def __init__(self, calibration: Calibration | None, table: Table, floor: float | None, far_off: float | None):
        """`floor` and `far_off` are the signal file's `[pairs]`; each is refused by name when a pair has points and it
        is missing."""
        self.calibration = calibration
        self.floor, self.far_off = floor, far_off
        self.counts = [len(pair.points) for pair in table.pairs]
        self.slots = [pair.slots for pair in table.pairs]
        self.at: list[list[tuple[int, int]]] = []
        if calibration is None:
            return
        if table.head.calibration != calibration.id:
            _fail("head.calibration", f"in the message's table is '{table.head.calibration}', not '{calibration.id}'")
        for pair in table.pairs:
            of = [table.cameras[slot] for slot in pair.slots]
            for name in pair.points:
                for camera in of:
                    if name not in camera.keypoints:
                        _fail(f"pairs.{pair.name}", f"{name} is not a keypoint of {camera.role}")
            self.at.append([tuple(camera.keypoints.index(name) for camera in of) for name in pair.points])
        if any(self.counts):
            if floor is None:
                _fail("pairs.floor", "is missing")
            if not (_finite(floor) and 0 <= floor <= 1):
                _fail("pairs.floor", "is not a number from 0 to 1")
            if far_off is None:
                _fail("pairs.far_off", "is missing")
            if not (_finite(far_off) and far_off > 0):
                _fail("pairs.far_off", "is not a number above 0")

    def step(self, keypoints, status) -> tuple:
        """One set's points, as `message.Record.points3d` holds them, from its `keypoints` and `status`."""
        nothing = (math.nan,) * 3
        if self.calibration is None:
            return tuple((nothing,) * n for n in self.counts)
        out = []
        for slots, at in zip(self.slots, self.at):
            points = []
            for two in at:
                seen = []
                for slot, k in zip(slots, two):
                    x, y, likelihood = (float(np.float32(v)) for v in keypoints[slot][k])
                    if status[slot] == Status.MEASURED and likelihood >= self.floor:
                        seen.append(Seen(slot, x, y, PAIR_ERROR_PX))
                found = self.calibration.triangulate_misfit(seen)
                far = found is None or found[2] > self.far_off
                points.append(nothing if far else tuple(float(np.float32(v)) for v in found[0]))
            out.append(tuple(points))
        return tuple(out)
