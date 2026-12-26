"""Named signals and sound features, as `docs/contracts/signals.md` states them: the reference reading, and the judge
that `include/xspectator/signals.hpp` and `sound.hpp` are held to.

- `load(path, table)` reads a signal file against the message's table; `SignalsError` names the setting that is wrong.
- `Signals(signal_set, rate_hz, rig).step(set, keypoints, status, head, features)` gives each signal's state, reason and
  count of changes for one set, as C++ `Signals::step` does. `rig` is a `SignalsRig`: how often each camera is due, and the
  calibration and the head shape that the head was found with.
- `SoundRef` computes a set's sound features from a card's samples, as C++ `Sound` does, with numpy's FFT where C++
  runs one Goertzel filter a bin; `sentinel_dead` and `placed_ns` are the contract's rules for the −5.0 V sentinel and
  for placing samples in time.

Plain and slow on purpose: a judge, never in a session. No list of signals ships; the fixture is a test's.
"""

from __future__ import annotations

import math
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

from wl_xspectator.message import MAX_KEYPOINTS, SLOTS, CameraEntry, Head, PairEntry, SignalState, State, Status, Table, Why

if TYPE_CHECKING:  # both read a signal file's settings themselves
    from wl_xspectator.calibration import Calibration
    from wl_xspectator.headshape import Shape

#: The kinds that read the head.
HEAD_KINDS = ("facing", "head_still", "head_in", "head_turning", "turned")
KINDS = ("inside", "apart", "seen", "present", "moving", "sound", "any", "all", *HEAD_KINDS)
#: The keys each kind requires, in the order they are checked; nothing else is taken (the contract's table).
KEYS = {
    "inside": ("camera", "keypoint", "polygon", "floor", "on_after_ms", "off_after_ms"),
    "apart": ("camera", "keypoints", "reference", "ratio", "floor", "on_after_ms", "off_after_ms"),
    "seen": ("camera", "keypoint", "floor", "on_after_ms", "off_after_ms"),
    "present": ("camera", "keypoints", "share", "floor", "on_after_ms", "off_after_ms"),
    "moving": ("camera", "keypoints", "reference", "window_ms", "speed", "floor", "on_after_ms", "off_after_ms"),
    "sound": ("feature", "above", "on_after_ms", "off_after_ms"),
    "any": ("of", "on_after_ms", "off_after_ms"),
    "all": ("of", "on_after_ms", "off_after_ms"),
    "facing": ("area", "error_most", "on_after_ms", "off_after_ms"),
    "head_still": ("within_mm", "within_deg", "for_ms", "error_most", "on_after_ms", "off_after_ms"),
    "head_in": ("box", "error_most", "on_after_ms", "off_after_ms"),
    "head_turning": ("faster_deg_s", "window_ms", "way", "error_most", "on_after_ms", "off_after_ms"),
    "turned": ("side", "from_deg", "last_ms", "error_most", "on_after_ms", "off_after_ms"),
}
WAYS = ("any", "toward", "away")
SIDES = ("left", "right")  # the animal's own
#: The time each head kind looks back over, the key it is set by.
_LOOKS_BACK = {"head_still": "for_ms", "head_turning": "window_ms", "turned": "last_ms"}
# The same limits as C++'s (signals.hpp, where each has its reason).
MOST_WINDOW_MS = 60_000.0
BEYOND_NOISE = 5.0
FACES = ("face_left", "face_right", "face_front")
SOUND_KEYS = ("window_ms", "shaking_high_pass_hz", "sentinel_tolerance_v", "sentinel_hold_ms")
HEAD_KEYS = ("likelihood_floor", "point_px", "points_least", "far_off", "rounds_most")
#: Their limits, as `include/xspectator/head_fit.hpp` and `head_shape.hpp` have them, where each has its reason.
LEAST_HEAD_POINTS = 4
PULLS_LESS = 2.0
MOST_ROUNDS = 1000
BAND_KEYS = ("band1_low_hz", "band1_high_hz", "band2_low_hz", "band2_high_hz")
#: The sound features, in the order they are computed and named in the message's table.
FEATURES = ("level_left", "level_right", "side", "band1_left", "band1_right", "band2_left", "band2_right", "loudness",
            "shaking")
SENTINEL_V = -5.0
POWER_FLOOR = 1e-20
KEEP_MS = 1000.0

OFF, ON, NOT_MEASURED = 0, 1, 2
#: A slot's status to the reason a signal reading it is not measured: no frame and lost are the camera (1), a wrong
#: lamp is the lamp (2), no model the model (3), blocked is blocked (10). Not due (5) is the camera (1) too: it has no
#: picture of this set.
_STATUS_WHY = {0: 0, 1: 1, 2: 1, 3: 2, 4: 3, 6: 10}  # not due (5) is never judged
_POSITIONS = ("inside", "apart", "moving")  # the kinds that read a keypoint's place, and so its likelihood's floor


class SignalsError(ValueError):
    """A signal file that cannot be used. `key` names the setting: `signal.<name>.<key>`, `sound.<key>` or `head.<key>`."""

    def __init__(self, message: str, key: str):
        super().__init__(message)
        self.key = key


@dataclass(frozen=True)
class SoundSettings:
    window_ms: float
    shaking_high_pass_hz: float
    sentinel_tolerance_v: float
    sentinel_hold_ms: float
    band1: tuple[float, float] | None = None
    band2: tuple[float, float] | None = None


@dataclass(frozen=True)
class HeadSettings:
    """`[head]`: how the head's place and direction are fitted (`docs/contracts/head-fit.md`, `headref.HeadFit`)."""

    likelihood_floor: float
    point_px: float
    points_least: int
    far_off: float
    rounds_most: int


@dataclass
class Rule:
    name: str
    kind: str
    slot: int = -1
    pair: bool = False
    keypoints: tuple[int, ...] = ()  # indices into every keypoint, table order
    reference: tuple[int, int] = (0, 0)
    polygon: tuple[tuple[float, float], ...] = ()
    feature: int = 0
    band: int = 0
    of: tuple[int, ...] = ()
    floor: float = 0.0
    on_after_ms: float = 0.0
    off_after_ms: float = 0.0
    ratio: float = 0.0
    share: float = 0.0
    window_ms: float = 0.0
    speed: float = 0.0
    above: float = 0.0
    error_most: float = 0.0
    within_mm: float = 0.0
    within_deg: float = 0.0
    for_ms: float = 0.0
    faster_deg_s: float = 0.0
    from_deg: float = 0.0
    last_ms: float = 0.0
    way: str = "any"
    side: str = "left"
    box: tuple[tuple[float, float, float], tuple[float, float, float]] = ((0.0,) * 3,) * 2  # its least and most corner


@dataclass
class SignalSet:
    rules: list[Rule]  # in the table's order of signals
    order: list[int]  # every any and all after what it reads
    sound: SoundSettings
    keypoints: int  # the table's, all cameras'
    features: int  # the table's sound features
    table: Table  # the one it was read against
    pairs_floor: float | None = None  # `[pairs] floor`: the likelihood from which a keypoint gives a pair's 3D point
    pairs_far_off: float | None = None  # `[pairs] far_off`: by how many errors the two lines may miss each other
    head: HeadSettings | None = None  # `[head]`: how the head is fitted; without it there is no head


@dataclass(frozen=True)
class SignalsRig:
    """What the signals need to know at open beside the signal file. Nothing defaults."""

    every: tuple[int, ...]  # slot k takes a picture in each `every[k]`-th set, set 0 included: the rig file's
    calibration: Calibration | None  # the ones the head is found with; None where there is none
    shape: Shape | None


def check_every(every) -> tuple[int, ...]:
    every = tuple(every)
    if len(every) != SLOTS or not all(type(e) is int and e >= 1 for e in every):
        raise ValueError(f"every is not {SLOTS} whole numbers from 1")
    return every


def face_slots(table: Table) -> tuple[int, ...]:
    """The slots whose cameras the head is found from (`headref.FACES`)."""
    return tuple(c.slot for c in table.cameras if c.role in FACES)


def no_face_due(faces, status) -> bool:
    """Whether no face camera was due in this set. One that the stereoscope blocks is never due."""
    seen = {int(status[k]) for k in faces}
    return Status.NOT_DUE in seen and seen <= {Status.NOT_DUE, Status.BLOCKED}


def covers_screen(area, calibration: Calibration) -> bool:
    """Whether the whole screen lies in the area, each of its corners taken `SCREEN_OFF_MM` toward the middle: a calibration
    knows them no better. So the four are inside, and no edge of the area runs through what is between them."""
    from wl_xspectator.calibration import SCREEN_OFF_MM  # it reads a signal file's settings itself

    a, b, c, d = (np.array(corner, float) for corner in calibration.screen)
    x = float(np.linalg.norm(b - a + c - d)) / 4 - SCREEN_OFF_MM
    y = float(np.linalg.norm(a - d + b - c)) / 4 - SCREEN_OFF_MM
    return (all(_inside(i * x, j * y, area) for i in (-1, 1) for j in (-1, 1))
            and not any(_crosses(p, q, x, y) for p, q in zip(area, (*area[1:], area[0]))))


def _crosses(p, q, x: float, y: float) -> bool:
    """Whether the line from `p` to `q` has a part strictly inside |x|, |y|: the shares of it between each pair of sides overlap."""
    parts = [(0.0, 1.0)]
    for a, b, most in ((p[0], q[0], x), (p[1], q[1], y)):
        if a == b:
            if abs(a) >= most:
                return False
        else:
            parts.append(tuple(sorted(((-most - a) / (b - a), (most - a) / (b - a)))))
    return max(low for low, _ in parts) < min(high for _, high in parts)


def feature_band(name: str) -> int:
    return 1 if name.startswith("band1_") else 2 if name.startswith("band2_") else 0


# ---- Reading a signal file ------------------------------------------------------------------------------------------


def _number(value) -> bool:
    try:
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    except OverflowError:  # a whole number of hundreds of digits
        return False


class _Reader:
    def __init__(self, path: Path, table: Table):
        self.path = path
        self.table = table
        self.roles = {c.role: c for c in table.cameras}
        self.pairs = {p.name: p for p in table.pairs}
        self.offsets = [sum(len(c.keypoints) for c in table.cameras[:k]) for k in range(len(table.cameras))]

    def fail(self, key: str, why: str):
        raise SignalsError(f"{self.path}: {key}: {why}", key)

    def number(self, values: dict, where: str, key: str, low=None, high=None, above=None, below=None) -> float:
        v = values[key]
        name = f"{where}.{key}"
        if not _number(v):
            self.fail(name, "is not a number")
        if low is not None and v < low:
            self.fail(name, f"is below {low:g}")
        if high is not None and v > high:
            self.fail(name, f"is above {high:g}")
        if above is not None and v <= above:
            self.fail(name, f"is not above {above:g}")
        if below is not None and v >= below:
            self.fail(name, f"is not below {below:g}")
        return float(v)

    def sound(self, document: dict) -> SoundSettings:
        if "sound" not in document:
            self.fail("sound", "is missing")
        values = document["sound"]
        if not isinstance(values, dict):
            self.fail("sound", "is not a table")
        for key in SOUND_KEYS:
            if key not in values:
                self.fail(f"sound.{key}", "is missing")
        unknown = sorted(set(values) - set(SOUND_KEYS) - set(BAND_KEYS))
        if unknown:
            self.fail(f"sound.{unknown[0]}", "is unknown")
        window = self.number(values, "sound", "window_ms", above=0)
        high_pass = self.number(values, "sound", "shaking_high_pass_hz", low=0)
        tolerance = self.number(values, "sound", "sentinel_tolerance_v", above=0)
        hold = self.number(values, "sound", "sentinel_hold_ms", above=0)
        bands = []
        for b in (1, 2):
            low_key, high_key = f"band{b}_low_hz", f"band{b}_high_hz"
            if (low_key in values) != (high_key in values):
                self.fail(f"sound.{high_key if low_key in values else low_key}", "is missing: a band has both edges or none")
            if low_key not in values:
                bands.append(None)
                continue
            low = self.number(values, "sound", low_key, low=0)
            high = self.number(values, "sound", high_key, above=low)
            bands.append((low, high))
        return SoundSettings(window, high_pass, tolerance, hold, bands[0], bands[1])

    def pair_settings(self, document: dict) -> tuple[float | None, float | None]:
        """`[pairs]`'s `floor` and `far_off`, or None with no `[pairs]`: `calibration.PairPoints` refuses that when it
        needs them."""
        if "pairs" not in document:
            return None, None
        values = document["pairs"]
        if not isinstance(values, dict):
            self.fail("pairs", "is not a table")
        for key in ("floor", "far_off"):
            if key not in values:
                self.fail(f"pairs.{key}", "is missing")
        unknown = sorted(set(values) - {"floor", "far_off"})
        if unknown:
            self.fail(f"pairs.{unknown[0]}", "is unknown")
        return self.number(values, "pairs", "floor", low=0, high=1), self.number(values, "pairs", "far_off", above=0)

    def head_settings(self, document: dict) -> HeadSettings | None:
        """`[head]`, or None without it: `headref.HeadFit` then has no head."""
        if "head" not in document:
            return None
        values = document["head"]
        if not isinstance(values, dict):
            self.fail("head", "is not a table")
        for key in HEAD_KEYS:
            if key not in values:
                self.fail(f"head.{key}", "is missing")
        unknown = sorted(set(values) - set(HEAD_KEYS))
        if unknown:
            self.fail(f"head.{unknown[0]}", "is unknown")

        def whole(key: str, low: int, high: int) -> int:
            x = self.number(values, "head", key, low=low, high=high)
            if x != math.floor(x):
                self.fail(f"head.{key}", "is not a whole number")
            return int(x)

        return HeadSettings(self.number(values, "head", "likelihood_floor", low=0, high=1),
                            self.number(values, "head", "point_px", above=0),
                            whole("points_least", LEAST_HEAD_POINTS, MAX_KEYPOINTS),
                            self.number(values, "head", "far_off", above=PULLS_LESS),
                            whole("rounds_most", 1, MOST_ROUNDS))

    def names_of(self, where: str, camera: str) -> tuple[tuple[str, ...], int]:
        """The keypoint names `camera` offers and where its keypoints begin among all of them (-1 for a pair)."""
        if camera in self.roles:
            entry = self.roles[camera]
            return entry.keypoints, self.offsets[entry.slot]
        return self.pairs[camera].points, -1

    def keypoint(self, where: str, key: str, name, camera: str) -> int:
        names, offset = self.names_of(where, camera)
        if not isinstance(name, str) or name not in names:
            self.fail(f"{where}.{key}", f"names no keypoint of {camera}: {name!r}")
        return names.index(name) + max(offset, 0)

    def keypoint_list(self, where: str, key: str, values: dict, camera: str, count=None) -> tuple[int, ...]:
        v = values[key]
        if not isinstance(v, list) or not v or (count is not None and len(v) != count):
            self.fail(f"{where}.{key}", f"is not a list of {count if count else 'one or more'} keypoint names")
        if len(set(map(str, v))) != len(v):
            self.fail(f"{where}.{key}", "names a keypoint twice")
        return tuple(self.keypoint(where, key, name, camera) for name in v)

    def rule(self, name: str, values, all_names: list[str]) -> Rule:
        where = f"signal.{name}"
        if not isinstance(values, dict):
            self.fail(where, "is not a table")
        if "kind" not in values:
            self.fail(f"{where}.kind", "is missing")
        kind = values["kind"]
        if kind not in KINDS:
            self.fail(f"{where}.kind", f"is not one of {', '.join(KINDS)}: {kind!r}")
        if kind in HEAD_KINDS and (not face_slots(self.table)
                                   or kind == "turned" and not {"face_left", "face_right"} <= set(self.roles)):
            self.fail(f"{where}.kind", f"needs {'both side face cameras' if kind == 'turned' else 'a face camera'} in the table")
        keys = KEYS[kind]
        for key in keys:
            if key not in values:
                self.fail(f"{where}.{key}", "is missing")
        unknown = sorted(set(values) - set(keys) - {"kind"})
        if unknown:
            self.fail(f"{where}.{unknown[0]}", "is unknown")
        rule = Rule(name, kind)
        for key in keys:
            v = values[key]
            if key == "camera":
                if not isinstance(v, str) or (v not in self.roles and v not in self.pairs):
                    self.fail(f"{where}.camera", f"is not a camera's role or a pair's name in the table: {v!r}")
                rule.pair = v not in self.roles
                rule.slot = -1 if rule.pair else self.roles[v].slot
            elif key == "keypoint":
                rule.keypoints = (self.keypoint(where, key, v, values["camera"]),)
            elif key == "keypoints":
                rule.keypoints = self.keypoint_list(where, key, values, values["camera"], 2 if kind == "apart" else None)
            elif key == "reference":
                rule.reference = self.keypoint_list(where, key, values, values["camera"], 2)
            elif key in ("polygon", "area"):
                if not isinstance(v, list) or len(v) < 3 or not all(
                    isinstance(p, list) and len(p) == 2 and all(_number(c) for c in p) for p in v
                ):
                    self.fail(f"{where}.{key}", "is not a list of three or more [x, y] corners")
                rule.polygon = tuple((float(p[0]), float(p[1])) for p in v)
            elif key == "feature":
                if not isinstance(v, str) or v not in self.table.sound:
                    self.fail(f"{where}.feature", f"is not a sound feature of the table: {v!r}")
                rule.feature = self.table.sound.index(v)
                rule.band = feature_band(v)
            elif key == "of":
                if not isinstance(v, list) or not v or not all(isinstance(n, str) for n in v):
                    self.fail(f"{where}.of", "is not a list of one or more signal names")
                if len(set(v)) != len(v):
                    self.fail(f"{where}.of", "names a signal twice")
                for other in v:
                    if other == name or other not in all_names:
                        self.fail(f"{where}.of", f"names no other signal of the file: {other!r}")
                rule.of = tuple(all_names.index(other) for other in v)
            elif key == "floor":
                rule.floor = self.number(values, where, key, low=0, high=1)
            elif key in ("on_after_ms", "off_after_ms", "ratio", "speed"):
                setattr(rule, key, self.number(values, where, key, low=0))
            elif key == "share":
                rule.share = self.number(values, where, key, above=0, high=1)
            elif key == "window_ms" and kind == "moving":
                rule.window_ms = self.number(values, where, key, above=0)
            elif key in ("window_ms", "for_ms", "last_ms"):
                setattr(rule, key, self.number(values, where, key, above=0, high=MOST_WINDOW_MS))
            elif key in ("error_most", "within_mm", "within_deg", "faster_deg_s"):
                setattr(rule, key, self.number(values, where, key, above=0))
            elif key == "from_deg":
                rule.from_deg = self.number(values, where, key, above=0, high=180)
            elif key in ("way", "side"):
                words = WAYS if key == "way" else SIDES
                if v not in words:
                    self.fail(f"{where}.{key}", f"is not one of {', '.join(words)}: {v!r}")
                setattr(rule, key, v)
            elif key == "box":
                if not isinstance(v, list) or len(v) != 2 or not all(
                    isinstance(p, list) and len(p) == 3 and all(_number(c) for c in p) for p in v
                ) or any(a == b for a, b in zip(*v)):
                    self.fail(f"{where}.box", "is not two [x, y, z] corners that differ in x, y and z")
                rule.box = tuple(tuple(float(f(a, b)) for a, b in zip(*v)) for f in (min, max))
            elif key == "above":
                rule.above = self.number(values, where, key)
        return rule


def load(path: str | Path, table: Table) -> SignalSet:
    """A signal file, read against the table its records go out under. Raises SignalsError naming the setting."""
    path = Path(path)
    reader = _Reader(path, table)
    try:
        document = tomllib.loads(path.read_bytes().decode())
    except (OSError, UnicodeDecodeError):
        raise SignalsError(f"{path}: cannot be read", "") from None
    except tomllib.TOMLDecodeError as e:
        raise SignalsError(f"{path}: is not TOML: {e}", "") from None
    unknown = sorted(set(document) - {"sound", "signal", "pairs", "head"})
    if unknown:
        reader.fail(unknown[0], "is unknown: a signal file holds [sound], [pairs], [head] and [signal.<name>]")
    sound = reader.sound(document)
    pairs = reader.pair_settings(document)
    head = reader.head_settings(document)
    defined = document.get("signal", {})
    if not isinstance(defined, dict):
        reader.fail("signal", "is not a table of signals")
    names = list(table.signals)
    for name in names:
        if name not in defined:
            reader.fail(f"signal.{name}", "is in the table but not in the file")
    extra = sorted(set(defined) - set(names))
    if extra:
        reader.fail(f"signal.{extra[0]}", "is not in the table")
    rules = [reader.rule(name, defined[name], names) for name in names]
    order = _order(reader, rules)
    keypoints = sum(len(c.keypoints) for c in table.cameras)
    return SignalSet(rules, order, sound, keypoints, len(table.sound), table, *pairs, head)


def _order(reader: _Reader, rules: list[Rule]) -> list[int]:
    """Every rule after the rules it reads; a rule on a circle is refused, the first in table order."""
    for start in range(len(rules)):
        seen, stack = set(), list(rules[start].of)
        while stack:
            r = stack.pop()
            if r == start:
                reader.fail(f"signal.{rules[start].name}.of", "goes round in a circle")
            if r not in seen:
                seen.add(r)
                stack.extend(rules[r].of)
    order: list[int] = []
    placed: set[int] = set()

    def place(r: int) -> None:
        if r in placed:
            return
        for other in rules[r].of:
            place(other)
        placed.add(r)
        order.append(r)

    for r in range(len(rules)):
        place(r)
    return order


def signal_names(path: str | Path) -> tuple[str, ...]:
    """The signals a file defines, in its own order: the order a table built from it lists them."""
    return tuple(tomllib.loads(Path(path).read_text()).get("signal", {}))


def table_of(run, signals, model: str = "truth@1") -> Table:
    """The table a simulated run's records go out under: its cameras' keypoints, its rig's pairs (each pair's points
    the names its two cameras share), `signals`, and the sound features."""
    cameras = tuple(CameraEntry(k, run.roles[k], model, tuple(run.names[k])) for k in range(len(run.roles)))
    pairs = tuple(
        PairEntry(p.name, tuple(p.slots), tuple(n for n in run.names[p.slots[0]] if n in run.names[p.slots[1]]))
        for p in run.rig.pairs
    )
    return Table(cameras, pairs, tuple(signals), FEATURES)


# ---- Judging, set by set --------------------------------------------------------------------------------------------


def holds(ms: float, rate_hz: float) -> int:
    """A hold or a window in sets: ceil(ms * rate_hz / 1000)."""
    return math.ceil(ms * rate_hz / 1000.0)


def _distance(ax: float, ay: float, bx: float, by: float) -> float:
    dx, dy = ax - bx, ay - by
    return math.sqrt(dx * dx + dy * dy)


def _inside(x: float, y: float, polygon) -> bool:
    """The even-odd rule, as C++ writes it."""
    inside = False
    j = len(polygon) - 1
    for i in range(len(polygon)):
        xi, yi = polygon[i]
        xj, yj = polygon[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def _median(values: list[float]) -> float:
    s = sorted(values)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


@dataclass
class _Held:
    on: bool = False
    pending: bool = False
    since: int = 0
    changes: int = 0
    why: int = 1  # of the last set judged; before the first, its camera has given no picture yet


@dataclass
class _Seen:
    """The head in a set that was judged: `why` 0 and its six numbers with their errors, or why it was not measured."""

    why: int
    at: tuple[float, ...] = ()  # x, y, z, mm; turn, nod, tilt, degrees
    error: tuple[float, ...] = ()  # of a change: the noise
    due: bool = True  # False: no face camera was; kept for `head_still` alone
    fit: tuple[float, ...] = ()  # the fit's error: a change's, between heads on other points
    on: frozenset[int] | None = None  # the keypoints it rests on; None where they are not known


def _same_points(a: _Seen, b: _Seen) -> bool:
    """Whether both rest on the same points: then their fixed errors cancel, and they are compared by their noise, else by the fit's."""
    return a.on is not None and a.on == b.on


def _short_way(degrees: float) -> float:
    return math.remainder(degrees, 360.0)


@dataclass
class _History:
    sets: int  # W
    entries: dict = field(default_factory=dict)  # set -> (why, tuple of (x, y) of the listed keypoints): `why` 0 if measured


class Signals:
    """The reference of C++ `Signals`: one `step` a set, the states in table order."""

    def __init__(self, signal_set: SignalSet, rate_hz: float, rig: SignalsRig):
        """Raises SignalsError naming a window that does not reach its camera's picture before, or, when a signal reads the
        head, a table that names another calibration or head shape."""
        if not (_number(rate_hz) and rate_hz > 0):
            raise ValueError("rate_hz is not above 0")
        self.set = signal_set
        self.rate_hz = float(rate_hz)
        self.every = check_every(rig.every)
        self.calibration, self.shape = rig.calibration, rig.shape
        self.faces = face_slots(signal_set.table)
        named = signal_set.table.head
        if any(r.kind in HEAD_KINDS for r in signal_set.rules):
            for key, theirs, here in (("calibration", named.calibration, rig.calibration.id if rig.calibration else ""),
                                      ("shape", named.shape, rig.shape.label if rig.shape else "")):
                if theirs != here:
                    raise SignalsError(f"head.{key}: in the message's table is '{theirs}', not '{here}'", f"head.{key}")
        for rule in signal_set.rules:
            key = "window_ms" if rule.kind == "moving" else _LOOKS_BACK.get(rule.kind)
            if key is None or rule.pair:
                continue
            every = self.every[rule.slot] if rule.kind == "moving" else min(self.every[k] for k in self.faces)
            if holds(getattr(rule, key), self.rate_hz) < every:
                name = f"signal.{rule.name}.{key}"
                raise SignalsError(f"{name}: does not reach the camera's picture before, {every} sets back", name)
        cameras, start = signal_set.table.cameras, 0
        self.head_points = []  # (slot, keypoint) of the face cameras' keypoints that are points of the shape
        self.steady = {}  # each side camera's keypoints that are points of the shape
        for c in cameras:
            if c.role in FACES[:2]:
                self.steady[c.role] = c.slot, [start + i for i, n in enumerate(c.keypoints)
                                               if rig.shape is not None and n in rig.shape.names]
            if c.slot in self.faces and rig.shape is not None:
                self.head_points += [(c.slot, start + i) for i, n in enumerate(c.keypoints) if n in rig.shape.names]
            start += len(c.keypoints)
        self.reset()

    def reset(self) -> None:
        self.held = [_Held() for _ in self.set.rules]
        self.history = {i: _History(holds(r.window_ms, self.rate_hz)) for i, r in enumerate(self.set.rules)
                        if r.kind == "moving"}
        self.heads: list[dict[int, _Seen]] = [{} for _ in self.set.rules]  # still, turning: by set
        self.direction: dict[int, tuple[int, float]] = {}  # turned: the last head measured well enough, its set and turn

    def step(self, set_: int, keypoints, status, head: Head, features) -> list[SignalState]:
        keypoints = np.asarray(keypoints, np.float32).reshape(-1, 3) if len(keypoints) else np.zeros((0, 3), np.float32)
        features = np.asarray(features, np.float32).reshape(-1)
        out: list[SignalState | None] = [None] * len(self.set.rules)
        kept = [False] * len(self.set.rules)
        for r in self.set.order:
            kept[r] = self._kept(r, keypoints, status, kept)
            if kept[r]:
                if self.set.rules[r].kind == "head_still":
                    self._keep(r, set_, _Seen(0, due=False), 2 * holds(self.set.rules[r].for_ms, self.rate_hz))
                out[r] = self._said(r)
                continue
            on, why = self._raw(r, set_, keypoints, status, head, features, out)
            out[r] = self._hold(r, set_, on, why)
        return out  # type: ignore[return-value]

    def _kept(self, r: int, keypoints, status, kept) -> bool:
        """Whether nothing it reads was due in this set."""
        rule = self.set.rules[r]
        if rule.kind in ("any", "all"):
            return all(kept[i] for i in rule.of)
        if rule.kind in HEAD_KINDS:
            return len(keypoints) == self.set.keypoints and no_face_due(self.faces, status)
        return (rule.kind != "sound" and not rule.pair and len(keypoints) == self.set.keypoints
                and int(status[rule.slot]) == Status.NOT_DUE)

    def _said(self, r: int) -> SignalState:
        h = self.held[r]
        return SignalState(NOT_MEASURED if h.why else ON if h.on else OFF, h.why, h.changes)

    def _hold(self, r: int, set_: int, on: bool, why: int) -> SignalState:
        rule, h = self.set.rules[r], self.held[r]
        h.why = why
        if why:
            if h.on:
                h.changes = (h.changes + 1) % 65536
            h.on = h.pending = False
            return self._said(r)
        if on == h.on:
            h.pending = False
        else:
            if not h.pending or set_ < h.since:
                h.pending, h.since = True, set_
            if set_ - h.since >= holds(rule.on_after_ms if on else rule.off_after_ms, self.rate_hz):
                h.on, h.pending = on, False
                h.changes = (h.changes + 1) % 65536
        return self._said(r)

    def _raw(self, r: int, set_: int, keypoints, status, head, features, out) -> tuple[bool, int]:
        rule = self.set.rules[r]
        if rule.kind in ("any", "all"):
            states = [out[i] for i in rule.of]
            whys = [s.why for s in states if s.state == NOT_MEASURED]
            if rule.kind == "any":
                if any(s.state == ON for s in states):
                    return True, 0
            elif any(s.state == OFF for s in states):
                return False, 0
            if whys:
                return False, min(whys)
            return rule.kind == "all", 0
        if rule.kind == "sound":
            if len(features) != self.set.features:
                return False, 4
            value = float(features[rule.feature])
            if math.isnan(value):
                band = self.set.sound.band1 if rule.band == 1 else self.set.sound.band2 if rule.band == 2 else ()
                return False, 6 if band is None else 4
            return value > rule.above, 0
        if rule.kind in HEAD_KINDS:
            return self._of_head(r, set_, keypoints, status, head)
        if rule.pair:
            return False, 5
        if len(keypoints) != self.set.keypoints:
            return False, 3
        why = _STATUS_WHY.get(int(status[rule.slot]), 1)
        read = list(rule.keypoints) + (list(rule.reference) if rule.kind in ("apart", "moving") else [])
        if rule.kind in _POSITIONS and not why:  # a camera not measured gives no keypoint: the reason is the camera's
            for k in read:
                x, y, likelihood = (float(v) for v in keypoints[k])
                if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(likelihood)) or likelihood < rule.floor:
                    why = 7
                    break
        if rule.kind == "moving":
            return self._moving(r, set_, keypoints, why)
        if why:
            return False, why
        if rule.kind == "inside":
            x, y, _ = (float(v) for v in keypoints[rule.keypoints[0]])
            return _inside(x, y, rule.polygon), 0
        if rule.kind == "apart":
            (a, b), (c, d) = rule.keypoints, rule.reference
            return _distance(*map(float, keypoints[a][:2]), *map(float, keypoints[b][:2])) > rule.ratio * _distance(
                *map(float, keypoints[c][:2]), *map(float, keypoints[d][:2])), 0
        seen = [float(keypoints[k][2]) >= rule.floor for k in rule.keypoints]
        if rule.kind == "seen":
            return seen[0], 0
        return sum(seen) >= rule.share * len(seen), 0  # present

    def _moving(self, r: int, set_: int, keypoints, why: int) -> tuple[bool, int]:
        """The median speed from the oldest set of the window whose inputs were measured. With none no speed is known: the
        lowest reason in the window, or the camera's, with no picture yet."""
        rule, history = self.set.rules[r], self.history[r]
        places = tuple((float(keypoints[k][0]), float(keypoints[k][1])) for k in rule.keypoints)
        window = {s: e for s, e in history.entries.items() if s < set_ and set_ - s <= history.sets}
        history.entries = {**window, set_: (why, places)}
        if why:
            return False, why
        known = [s for s, (gap, _) in window.items() if not gap]
        if not known:
            return False, min((gap for gap, _ in window.values()), default=1)
        then = min(known)
        seconds = (set_ - then) / self.rate_hz
        speeds = [_distance(x, y, ox, oy) / seconds for (x, y), (ox, oy) in zip(places, window[then][1])]
        c, d = rule.reference
        reference = _distance(*map(float, keypoints[c][:2]), *map(float, keypoints[d][:2]))
        return _median(speeds) > rule.speed * reference, 0

    # ---- The head ----

    def _of_head(self, r: int, set_: int, keypoints, status, head: Head) -> tuple[bool, int]:
        rule = self.set.rules[r]
        # Between two heads on the same points every fixed error cancels, and the noise is left; against the world all of it counts.
        total, fit = (*head.mm_error, *head.deg_error), (*head.mm_fit, *head.deg_fit)
        errors = (*head.mm_noise, *head.deg_noise) if rule.kind in ("head_still", "head_turning") else total
        numbers = tuple(float(np.float32(v)) for v in (*head.mm, *head.deg, *errors, *fit))
        measured = head.state == State.OFF and all(map(math.isfinite, numbers))
        at, error, fit = numbers[:6], numbers[6:12], numbers[12:]
        seen_on = None
        lost = False  # no head was found, with the pictures there
        if len(keypoints) != self.set.keypoints:
            why = 3
        elif all(int(status[k]) == Status.BLOCKED for k in self.faces):
            why = 10
        elif self.calibration is None:
            why = 5
        elif self.shape is None or self.set.head is None:
            why = 6
        elif not measured:
            why, lost = int(head.why) or 7, True
        else:
            why = 0 if self._error(rule, at, error) <= rule.error_most else 11
            seen_on = self._rests_on(keypoints, status, head)
        if rule.kind == "head_still":
            return self._still(r, set_, _Seen(why, at, error, True, fit, seen_on), status)
        if rule.kind == "head_turning":
            return self._turning(r, set_, _Seen(why, at, error, True, fit, seen_on))
        if rule.kind == "turned" and lost:
            return self._face_lost(r, set_, keypoints, status, why)
        if why:
            return False, why
        if rule.kind == "head_in":
            return all(low <= v <= high for v, low, high in zip(at, *rule.box)), 0
        if rule.kind == "turned":
            self.direction[r] = set_, at[3]
            return self._side(rule, at[3]) == rule.side, 0
        turn, nod = math.radians(at[3]), math.radians(at[4])  # the skull's z axis, R (0, 0, 1); a tilt does not move it
        ahead = math.sin(turn) * math.cos(nod), math.sin(nod), math.cos(turn) * math.cos(nod)
        met = self.calibration.meet_screen(at[:3], [a + b for a, b in zip(at[:3], ahead)])
        return met is not None and _inside(*met, rule.polygon), 0

    def _rests_on(self, keypoints, status, head: Head) -> frozenset[int] | None:
        """The keypoints `HeadFit` gave the head from, by its own rule: the shape's points in the face cameras measured, at or above the
        floor. None when it left one out, for the message does not say which, or used another number of them."""
        on = frozenset(k for slot, k in self.head_points if int(status[slot]) == Status.MEASURED and np.isfinite(keypoints[k]).all()
                       and float(keypoints[k][2]) >= self.set.head.likelihood_floor)
        return on if head.left_out == 0 and head.used == len(on) else None

    def _error(self, rule: Rule, at, error) -> float:
        """What is held against `error_most`: degrees or mm."""
        if rule.kind == "head_in":
            return max(error[:3])
        if rule.kind == "head_still":
            return max(error)
        if rule.kind != "facing":
            return error[3]
        place = math.degrees(math.atan2(max(error[:3]), math.dist(self._screen_center(), at[:3])))
        return math.sqrt(max(error[3:5]) ** 2 + place ** 2)

    def _screen_center(self) -> list[float]:
        return np.mean(np.array(self.calibration.screen, float), axis=0).tolist()

    def _keep(self, r: int, set_: int, now: _Seen, back: int) -> dict[int, _Seen]:
        """The heads of the `back` sets before this one; keeps this one's."""
        before = {s: h for s, h in self.heads[r].items() if s < set_ and set_ - s <= back}
        self.heads[r] = {**before, set_: now}
        return before

    @staticmethod
    def _gap_why(before: dict[int, _Seen], set_: int, back: int) -> int:
        """Why no head of the window is known: the lowest reason in it, or the camera's, with no picture yet."""
        return min((h.why for s, h in before.items() if h.why and set_ - s <= back), default=1)

    def _still(self, r: int, set_: int, now: _Seen, status) -> tuple[bool, int]:
        """Over the sets a face camera was due in, from now to the first at or before `for_ms` ago: a set that never came was
        one if its number says so for a camera that is not blocked."""
        rule = self.set.rules[r]
        back = holds(rule.for_ms, self.rate_hz)
        before = self._keep(r, set_, now, 2 * back)
        if now.why:
            return False, now.why
        every = [self.every[k] for k in self.faces if int(status[k]) != Status.BLOCKED]
        never_came = _Seen(int(Why.CAMERA))
        due = {s: before.get(s, never_came) for s in range(max(0, set_ - 2 * back), set_)
               if (before[s].due if s in before else any(s % e == 0 for e in every))}
        start = max((s for s in due if set_ - s >= back), default=None)
        looked = [h for s, h in due.items() if start is None or s >= start]
        whys = [h.why for h in looked if h.why] + ([int(Why.CAMERA)] if start is None else [])
        known = [now] + [h for h in looked if not h.why]
        same = [now] + [h for h in known[1:] if _same_points(now, h)]
        cancels = _same_points(now, now) and len(same) == len(known)

        def beyond(heads: list[_Seen], errors: list[tuple[float, ...]], times: float) -> bool:
            """Whether one of the six numbers moved by more than its `within` and so many errors of a difference."""
            for i in range(6):
                values = [h.at[i] - now.at[i] if i < 3 else _short_way(h.at[i] - now.at[i]) for h in heads]
                within = rule.within_mm if i < 3 else rule.within_deg
                if max(values) - min(values) > within + times * math.sqrt(2) * max(e[i] for e in errors):
                    return True
            return False

        if beyond(same, [h.error for h in same], BEYOND_NOISE):
            return False, 0  # it moved, whatever the gaps hide, and whatever the heads on other points say
        fits = [h.fit for h in known]
        if not cancels:
            if max(map(max, fits)) > rule.error_most:
                return False, min([*whys, int(Why.TOO_ROUGH)])
            if beyond(known, fits, BEYOND_NOISE):
                return False, 0
        if beyond(known, fits, 0.0):
            whys.append(int(Why.TOO_ROUGH))
        return (False, min(whys)) if whys else (True, 0)

    def _turning(self, r: int, set_: int, now: _Seen) -> tuple[bool, int]:
        rule = self.set.rules[r]
        back = holds(rule.window_ms, self.rate_hz)
        before = self._keep(r, set_, now, back)
        if now.why:
            return False, now.why
        good = [s for s, h in before.items() if not h.why]
        if not good:
            return False, self._gap_why(before, set_, back)
        center = self._screen_center()
        middle = math.degrees(math.atan2(center[0] - now.at[0], center[2] - now.at[2]))

        def beyond(s: int) -> float:
            """How far it turned since that set beyond the rule's own speed, the way asked."""
            if rule.way == "any":
                turned = abs(_short_way(now.at[3] - before[s].at[3]))
            else:  # by how much it is nearer the screen's center, seen from where the head is now
                turned = abs(_short_way(before[s].at[3] - middle)) - abs(_short_way(now.at[3] - middle))
                if rule.way == "away":
                    turned = -turned
            return turned - rule.faster_deg_s * ((set_ - s) / self.rate_hz)

        first, same = min(good), min((s for s in good if _same_points(now, before[s])), default=None)
        over = beyond(first)
        # Over the whole window it is faster, and heads on the same points show that it is no jump between points.
        if over > 0 and same is not None and beyond(same) > BEYOND_NOISE * math.sqrt(now.error[3] ** 2 + before[same].error[3] ** 2):
            return True, 0
        if same != first:
            errors = now.fit[3], before[first].fit[3]
            if max(errors) > rule.error_most:
                return False, 11
            if over > BEYOND_NOISE * math.sqrt(errors[0] ** 2 + errors[1] ** 2):
                return True, 0
        return False, 11 if over > 0 else 0

    @staticmethod
    def _side(rule: Rule, turn: float) -> str | None:
        return None if abs(turn) < rule.from_deg else "left" if turn > 0 else "right"

    def _face_lost(self, r: int, set_: int, keypoints, status, why: int) -> tuple[bool, int]:
        """By the last direction and by the side camera that sees more of the head; not measured where they do not agree,
        nor without a picture of both: a camera that gave none does not see less."""
        rule = self.set.rules[r]
        without = [int(status[slot]) for slot, _ in self.steady.values() if int(status[slot]) != Status.MEASURED]
        if without:
            return False, min((_STATUS_WHY.get(s, 1) for s in without if s != Status.NOT_DUE), default=why)
        seen = {role: sum(1 for k in points if np.isfinite(keypoints[k]).all()
                          and float(keypoints[k][2]) >= self.set.head.likelihood_floor)
                for role, (_, points) in self.steady.items()}
        left, right = (seen[role] for role in FACES[:2])
        nearer = "left" if left > right else "right" if right > left else None
        last, turn = self.direction.get(r, (None, 0.0))
        if last is None or not 0 <= set_ - last <= holds(rule.last_ms, self.rate_hz):
            return False, why
        side = self._side(rule, turn)
        return (side == rule.side, 0) if side is not None and side == nearer else (False, why)


# ---- Sound features -------------------------------------------------------------------------------------------------


def ns_of_ms(ms: float) -> int:
    """ms to whole ns: floor(ms * 1e6 + 0.5), as C++ `daq::ns_of_ms`."""
    return math.floor(ms * 1e6 + 0.5)


def placed_ns(arrived_ns, frames, rate_hz: float, delay_ns: int) -> np.ndarray:
    """Each sample's placed time, from its block's arrival (one per block) and the block's frames: the contract's
    `arrived_ns - delay_ns - floor((F - 1 - i) * 1e9 / rate_hz)`, never at or before the sample before it."""
    parts = []
    for arrived, f in zip(arrived_ns, frames):
        back = np.floor((f - 1 - np.arange(f, dtype=np.int64)) * 1e9 / rate_hz).astype(np.int64)
        parts.append(int(arrived) - int(delay_ns) - back)
    c = np.concatenate(parts) if parts else np.zeros(0, np.int64)
    i = np.arange(len(c), dtype=np.int64)
    return np.maximum.accumulate(c - i) + i if len(c) else c


def sentinel_dead(x, rate_hz: float, tolerance_v: float, hold_ms: float) -> np.ndarray:
    """Which samples of one channel the −5.0 V sentinel makes not measured (the contract's rule), for a stream with
    no sample missing."""
    hold = holds(hold_ms, rate_hz)
    band = np.abs(np.asarray(x, np.float32).astype(np.float64) - SENTINEL_V) <= tolerance_v
    dead = np.zeros(len(band), bool)
    if not len(band):
        return dead
    edges = np.flatnonzero(np.diff(band.astype(np.int8))) + 1
    is_dead = False
    for start, end in zip(np.r_[0, edges], np.r_[edges, len(band)]):
        if band[start]:
            if is_dead or end - start >= hold:
                dead[start:end] = is_dead = True
        elif is_dead:
            if end - start >= hold:
                dead[start : start + hold] = True
                is_dead = False
            else:
                dead[start:end] = True
    return dead


class SoundRef:
    """C++ `Sound`'s reference, over a whole stream at once. `samples` is (N, width) volts laid out by the
    card's `channels`, of which it reads three; `placed` each sample's placed time (`placed_ns`); `index` each sample's number (no number missing in a
    stream given here, but a test may cut one out)."""

    LEFT, RIGHT, ACC = "MIC", "MIC2", "ACC"

    def __init__(self, facts, settings: SoundSettings, samples, placed, index=None):
        self.facts, self.settings = facts, settings
        self.rate = float(facts.rate_hz)
        nyquist = self.rate / 2
        for b, band in ((1, settings.band1), (2, settings.band2)):
            if band is not None and band[1] > nyquist:
                raise ValueError(f"sound.band{b}_high_hz: is above the card's Nyquist frequency, {nyquist:g} Hz")
        if settings.shaking_high_pass_hz >= nyquist:
            raise ValueError(f"sound.shaking_high_pass_hz: is not below the card's Nyquist frequency, {nyquist:g} Hz")
        self.samples = np.asarray(samples, np.float32)
        self.placed = np.asarray(placed, np.int64)
        self.index = np.arange(len(self.placed), dtype=np.int64) if index is None else np.asarray(index, np.int64)
        self.window_ns = ns_of_ms(settings.window_ms)
        self.column = {name: facts.channels.index(name) for name in (self.LEFT, self.RIGHT, self.ACC)}
        self.dead = {name: sentinel_dead(self.samples[:, c], self.rate, settings.sentinel_tolerance_v,
                                         settings.sentinel_hold_ms) for name, c in self.column.items()}

    def _window(self, start_ns: int, end_ns: int) -> tuple[int, int] | None:
        """The window's first and last sample, if it is covered: a sample before it and after it, none missing."""
        a, b = start_ns - self.window_ns, end_ns + self.window_ns
        first = int(np.searchsorted(self.placed, a, "left"))
        last = int(np.searchsorted(self.placed, b, "right")) - 1
        if first < 1 or last > len(self.placed) - 2 or last < first:
            return None
        if self.index[last + 1] - self.index[first - 1] != last - first + 2:
            return None
        return first, last

    def _powers(self, name: str, w: tuple[int, int]):
        """The channel's DFT power per bin (w_k |X_k|^2 / N^2) and the bins' frequencies; None if not measured."""
        first, last = w
        if self.dead[name][first : last + 1].any():
            return None
        x = self.samples[first : last + 1, self.column[name]].astype(np.float64)
        n = len(x)
        spectrum = np.fft.rfft(x)
        k = np.arange(len(spectrum))
        weight = np.full(len(spectrum), 2.0)
        weight[0] = 1.0
        if n % 2 == 0:
            weight[-1] = 1.0
        return weight * np.abs(spectrum) ** 2 / n**2, k * self.rate / n, x

    @staticmethod
    def _db(power: float) -> float:
        return 10 * math.log10(max(power, POWER_FLOOR))

    def features(self, start_ns: int, end_ns: int) -> tuple[np.ndarray, bool]:
        """One set's features, in `FEATURES` order, as float32; and whether placed by arrival alone."""
        out = dict.fromkeys(FEATURES, math.nan)
        w = self._window(start_ns, end_ns)
        bands = {1: self.settings.band1, 2: self.settings.band2}
        if w is not None:
            for side, name in (("left", self.LEFT), ("right", self.RIGHT)):
                got = self._powers(name, w)
                if got is None:
                    continue
                power, freq, x = got
                out[f"level_{side}"] = self._db(float(np.mean(x * x)))
                for b, band in bands.items():
                    if band is not None:
                        out[f"band{b}_{side}"] = self._db(float(power[(freq >= band[0]) & (freq <= band[1])].sum()))
            got = self._powers(self.ACC, w)
            if got is not None:
                power, freq, _ = got
                out["shaking"] = self._db(float(power[freq > self.settings.shaking_high_pass_hz].sum()))
            left, right = out["level_left"], out["level_right"]
            if not (math.isnan(left) or math.isnan(right)):
                out["side"], out["loudness"] = left - right, max(left, right)
        return np.array([out[f] for f in FEATURES], np.float32), self.facts.delay_ms is None
