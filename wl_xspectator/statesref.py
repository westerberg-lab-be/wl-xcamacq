"""States and the animal's usual, as `docs/contracts/states.md` states them: the reference reading, and the judge that
`include/xspectator/states.hpp` is held to.

- `load_states(path, table, signals)` reads a states file; `StatesError` names the setting that is wrong.
- `load_usual(path, state_set, animal)` and `save_usual(path, usual, animal)` read and write an animal's `usual.json`;
  `UsualError` names a file that cannot be used, another animal's included, which stays as it is.
- `States(state_set, usual, rate_hz, rig)` takes each set's record (`step`), says which states hold (`now`), and gives the
  usual with the session added (`close`).

Plain and slow on purpose: a judge, never in a session.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import struct
import tomllib
from dataclasses import dataclass
from pathlib import Path

from wl_xspectator.message import MAX_NAME_BYTES, Record, Status, Table
from wl_xspectator.pagemsg import PageOut, PageSource, PageState
from wl_xspectator.signalsref import (
    _STATUS_WHY, SignalSet, SignalsRig, _distance, _median, _number, check_every, covers_screen, face_slots, holds, no_face_due,
)

VERSION = 1
SHAKING = "shaking"
MAX_MINUTES = 1440
MAX_ANIMAL_BYTES = 64
MAX_FACTOR = 1e10
DB_TO_LOG = 0.11512925464970229  # ln(10) / 20
OFF, ON, NOT_MEASURED = 0, 1, 2
_LIDS_KEYS = ("camera", "upper", "lower", "reference", "floor")
_MOVEMENT_KEYS = ("name", "camera", "keypoints", "reference", "window_ms", "floor")
_DROWSY_KEYS = ("ratio", "hold_s", "lids")
_AWAY_KEYS = ("hold_s", "facing", "turned")
_RESTLESS_KEYS = ("hold_s", "k", "spread_least", "today_min", "sessions", "shaking", "movement")


class StatesError(ValueError):
    """A states file that cannot be used. `key` names the setting, as `restless.k` or `drowsy.lids.0.upper`."""

    def __init__(self, message: str, key: str):
        super().__init__(message)
        self.key = key


class UsualError(ValueError):
    """A usual file that cannot be read, or a session that cannot be put in one."""


@dataclass(frozen=True)
class Lids:
    camera: str
    slot: int
    upper: int  # an index into the camera's keypoints
    lower: int
    reference: tuple[int, int]
    floor: float


@dataclass(frozen=True)
class Movement:
    name: str
    slot: int
    keypoints: tuple[int, ...]
    reference: tuple[int, int]
    window_ms: float
    floor: float
    settings: str  # the hash its minutes are kept under


@dataclass(frozen=True)
class LookingAway:
    """`[looking_away]`: the signals it is judged from, by index."""

    hold_s: float
    facing: int
    turned: tuple[int, int]  # one a side, in the file's order


@dataclass(frozen=True)
class StateSet:
    ratio: float
    drowsy_hold_s: float
    lids: tuple[Lids, ...]
    restless_hold_s: float
    k: float
    spread_least: float
    today_min: float
    sessions: int
    movement: tuple[Movement, ...]
    shaking: int | None  # its index in the table's sound features
    shaking_settings: str
    keypoints: tuple[int, ...]  # how many each camera has
    features: int
    looking_away: LookingAway | None  # None: not set up
    signals: SignalSet


# ---- Reading a states file ------------------------------------------------------------------------------------------


def _hex(value: float) -> str:
    return struct.pack(">d", value).hex()


def _hash(lines: list[str]) -> str:
    return hashlib.sha256("".join(line + "\n" for line in lines).encode()).hexdigest()


class _Reader:
    def __init__(self, path: Path, table: Table):
        self.path = path
        self.table = table

    def fail(self, key: str, why: str):
        raise StatesError(f"{self.path}: {key}: {why}", key)

    def table_of(self, values, where: str, keys: tuple[str, ...]) -> dict:
        if not isinstance(values, dict):
            self.fail(where, "is not a table")
        for key in keys:
            if key not in values:
                self.fail(f"{where}.{key}", "is missing")
        unknown = sorted(set(values) - set(keys))
        if unknown:
            self.fail(f"{where}.{unknown[0]}", "is unknown")
        return values

    def number(self, values: dict, where: str, key: str, low=None, above=None, high=None) -> float:
        v, name = values[key], f"{where}.{key}"
        if not _number(v):
            self.fail(name, "is not a number")
        if low is not None and v < low:
            self.fail(name, f"is below {low:g}")
        if above is not None and v <= above:
            self.fail(name, f"is not above {above:g}")
        if high is not None and v > high:
            self.fail(name, f"is above {high:g}")
        return float(v)

    def entries(self, values: dict, where: str, key: str) -> list:
        v = values[key]
        if not isinstance(v, list) or not v:
            self.fail(f"{where}.{key}", "is not a list of one or more tables")
        return v

    def camera(self, values: dict, where: str) -> int:
        roles = [c.role for c in self.table.cameras]
        if values["camera"] not in roles:
            self.fail(f"{where}.camera", "is not a camera's role in the table")
        return roles.index(values["camera"])

    def keypoint(self, name, where: str, slot: int) -> int:
        names = self.table.cameras[slot].keypoints
        if not isinstance(name, str) or name not in names:
            self.fail(where, f"names no keypoint of {self.table.cameras[slot].role}")
        return names.index(name)

    def keypoints(self, values: dict, where: str, key: str, slot: int, count: int | None = None) -> tuple[int, ...]:
        v, name = values[key], f"{where}.{key}"
        if not isinstance(v, list) or not v or (count is not None and len(v) != count):
            self.fail(name, f"is not a list of {count or 'one or more'} keypoint names")
        out = tuple(self.keypoint(n, name, slot) for n in v)
        if len(set(out)) != len(out):
            self.fail(name, "names a keypoint twice")
        return out


def load_states(path: str | Path, table: Table, signals: SignalSet) -> StateSet:
    """`signals` is the signal file read against the same table: the feature `shaking` was made with its `[sound]`, and
    looking away is judged from its signals."""
    sound = signals.sound
    path = Path(path)
    r = _Reader(path, table)
    try:
        document = tomllib.loads(path.read_bytes().decode())
    except (OSError, UnicodeDecodeError):
        raise StatesError(f"{path}: cannot be read", "") from None
    except tomllib.TOMLDecodeError as e:
        raise StatesError(f"{path}: is not TOML: {e}", "") from None
    for key in ("drowsy", "restless"):
        if key not in document:
            r.fail(key, "is missing")
    unknown = sorted(set(document) - {"drowsy", "restless", "looking_away"})
    if unknown:
        r.fail(unknown[0], "is unknown: a states file holds [drowsy], [restless] and [looking_away]")

    drowsy = r.table_of(document["drowsy"], "drowsy", _DROWSY_KEYS)
    ratio = r.number(drowsy, "drowsy", "ratio", above=0)
    drowsy_hold = r.number(drowsy, "drowsy", "hold_s", above=0, high=3600)
    lids = []
    for i, entry in enumerate(r.entries(drowsy, "drowsy", "lids")):
        where = f"drowsy.lids.{i}"
        r.table_of(entry, where, _LIDS_KEYS)
        slot = r.camera(entry, where)
        upper = r.keypoint(entry["upper"], f"{where}.upper", slot)
        lower = r.keypoint(entry["lower"], f"{where}.lower", slot)
        if upper == lower:
            r.fail(f"{where}.lower", "is the upper lid's keypoint")
        reference = r.keypoints(entry, where, "reference", slot, 2)
        floor = r.number(entry, where, "floor", low=0, high=1)
        lids.append(Lids(entry["camera"], slot, upper, lower, reference, floor))

    restless = r.table_of(document["restless"], "restless", _RESTLESS_KEYS)
    hold = r.number(restless, "restless", "hold_s", above=0, high=3600)
    k = r.number(restless, "restless", "k", above=0)
    spread = r.number(restless, "restless", "spread_least", above=0)
    today = r.number(restless, "restless", "today_min", above=0, high=1440)
    if today * 60 < hold:
        r.fail("restless.today_min", "is shorter than one hold_s")
    sessions = restless["sessions"]
    if type(sessions) is not int or not 1 <= sessions <= 1000:
        r.fail("restless.sessions", "is not a whole number from 1 to 1000")
    if not isinstance(restless["shaking"], bool):
        r.fail("restless.shaking", "is not true or false")
    if restless["shaking"] and SHAKING not in table.sound:
        r.fail("restless.shaking", "is true, but the table has no sound feature shaking")
    movement: list[Movement] = []
    for i, entry in enumerate(r.entries(restless, "restless", "movement")):
        where = f"restless.movement.{i}"
        r.table_of(entry, where, _MOVEMENT_KEYS)
        name = entry["name"]
        if (not isinstance(name, str) or not 1 <= len(name.encode()) <= MAX_NAME_BYTES
                or any(ord(c) < 0x20 or ord(c) == 0x7F for c in name)):
            r.fail(f"{where}.name", f"is not a name of 1 to {MAX_NAME_BYTES} bytes without control characters")
        if name == SHAKING or name in [m.name for m in movement]:
            r.fail(f"{where}.name", "is another source's name")
        slot = r.camera(entry, where)
        if slot in [m.slot for m in movement]:
            r.fail(f"{where}.camera", "is another movement's camera")
        keypoints = r.keypoints(entry, where, "keypoints", slot)
        reference = r.keypoints(entry, where, "reference", slot, 2)
        window = r.number(entry, where, "window_ms", above=0, high=60000)
        floor = r.number(entry, where, "floor", low=0, high=1)
        camera = table.cameras[slot]
        settings = _hash([
            "movement 1", f"hold_s {_hex(hold)}", f"camera {camera.role}", f"model {camera.model}",
            *(f"keypoint {camera.keypoints[n]}" for n in keypoints),
            *(f"reference {camera.keypoints[n]}" for n in reference),
            f"window_ms {_hex(window)}", f"floor {_hex(floor)}",
        ])
        movement.append(Movement(name, slot, keypoints, reference, window, floor, settings))
    away = None
    if "looking_away" in document:
        values = r.table_of(document["looking_away"], "looking_away", _AWAY_KEYS)
        away_hold = r.number(values, "looking_away", "hold_s", above=0, high=3600)
        named = {rule.name: i for i, rule in enumerate(signals.rules)}

        def is_kind(name, kind: str) -> bool:
            return isinstance(name, str) and name in named and signals.rules[named[name]].kind == kind

        if not is_kind(values["facing"], "facing"):
            r.fail("looking_away.facing", "names no facing signal of the signal file")
        turned = values["turned"]
        if (not isinstance(turned, list) or len(turned) != 2 or not all(is_kind(n, "turned") for n in turned)
                or len({signals.rules[named[n]].side for n in turned}) != 2):
            r.fail("looking_away.turned", "is not two turned signals of the signal file, one a side")
        away = LookingAway(away_hold, named[values["facing"]], (named[turned[0]], named[turned[1]]))
    return StateSet(ratio, drowsy_hold, tuple(lids), hold, k, spread, today, sessions, tuple(movement),
                    table.sound.index(SHAKING) if restless["shaking"] else None,
                    _hash(["shaking 1", f"hold_s {_hex(hold)}",
                           f"shaking_high_pass_hz {_hex(sound.shaking_high_pass_hz)}",
                           f"window_ms {_hex(sound.window_ms)}"]),
                    tuple(len(c.keypoints) for c in table.cameras), len(table.sound), away, signals)


# ---- The usual ------------------------------------------------------------------------------------------------------

_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_SETTINGS = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class UsualSource:
    name: str
    settings: str
    minutes: tuple[float, ...]


@dataclass(frozen=True)
class UsualSession:
    day: str
    sources: tuple[UsualSource, ...]


@dataclass(frozen=True)
class Usual:
    sessions: tuple[UsualSession, ...] = ()  # the oldest first


def _is_animal(animal: object) -> bool:
    try:
        size = len(animal.encode("utf-8")) if isinstance(animal, str) else 0
    except UnicodeEncodeError:
        return False
    return 1 <= size <= MAX_ANIMAL_BYTES and not any(ord(c) < 0x20 or ord(c) == 0x7F for c in animal)


def _read_usual(path: Path, animal: str) -> Usual:
    def need(ok: bool, what: str) -> None:
        if not ok:
            raise UsualError(f"{path}: {what}")

    need(_is_animal(animal),
         f"the animal's id asked for is not 1 to {MAX_ANIMAL_BYTES} bytes of UTF-8 without control characters")
    if not os.path.lexists(path):
        return Usual()

    try:
        document = json.loads(path.read_bytes().decode())
    except (OSError, ValueError, RecursionError):
        raise UsualError(f"{path}: cannot be read as JSON") from None
    need(isinstance(document, dict) and set(document) == {"v", "animal", "sessions"},
         "does not hold v, animal and sessions alone")
    need(type(document["v"]) is int and document["v"] == VERSION, f"v is not {VERSION}")
    need(_is_animal(document["animal"]), "animal is not an id")
    need(document["animal"] == animal, f"is of the animal '{document['animal']}', not of '{animal}'")
    need(isinstance(document["sessions"], list), "sessions is not a list")
    sessions = []
    for i, session in enumerate(document["sessions"]):
        need(isinstance(session, dict) and set(session) == {"day", "sources"},
             f"session {i} is not a day and its sources")
        need(isinstance(session["day"], str) and bool(_DAY.fullmatch(session["day"])),
             f"session {i}: day is not YYYY-MM-DD")
        need(isinstance(session["sources"], dict), f"session {i}: sources is not an object")
        sources = []
        for name, source in session["sources"].items():
            need(isinstance(source, dict) and set(source) == {"settings", "minutes"},
                 f"session {i}: a source is not its settings and minutes")
            need(isinstance(source["settings"], str) and bool(_SETTINGS.fullmatch(source["settings"])),
                 f"session {i}: settings is not 64 hex digits")
            need(isinstance(source["minutes"], list) and all(_number(m) and m >= 0 for m in source["minutes"]),
                 f"session {i}: minutes are not numbers of 0 or more")
            sources.append(UsualSource(name, source["settings"], tuple(map(float, source["minutes"]))))
        sessions.append(UsualSession(session["day"], tuple(sources)))
    return Usual(tuple(sessions))


def load_usual(path: str | Path, state_set: StateSet, animal: str) -> Usual:
    """The file's last `sessions` sessions; none if there is no file. Raises UsualError naming a file it cannot use, or
    one that is not `animal`'s."""
    return Usual(_read_usual(Path(path), animal).sessions[-state_set.sessions:])


def save_usual(path: str | Path, usual: Usual, animal: str) -> None:
    """Written beside `path` and renamed. Raises UsualError rather than replace a file that cannot be read, or another
    animal's."""
    path = Path(path)
    _read_usual(path, animal)
    document = {"v": VERSION, "animal": animal, "sessions": [
        {"day": s.day, "sources": {o.name: {"settings": o.settings, "minutes": list(o.minutes)} for o in s.sources}}
        for s in usual.sessions]}
    beside = path.with_name(path.name + ".new")
    beside.write_text(json.dumps(document, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n",
                      encoding="utf-8")
    os.replace(beside, path)


# ---- Judging --------------------------------------------------------------------------------------------------------


class _Source:
    """One source's values, set by set: `window[set]` is (value or None, why), or None where its camera was not due."""

    def __init__(self, name: str, settings: str, movement: Movement | None, every: int):
        self.name = name
        self.settings = settings
        self.movement = movement
        self.every = every
        self.window: dict[int, tuple[float | None, int] | None] = {}
        self.places: dict[int, tuple] = {}  # a movement's keypoints, at each measured set
        self.minutes: list[float] = []
        self.start = 0, 0  # its first kept minute's number and lab time (us, 0 unknown)
        self.today_made = False
        self.usuals: dict[str, tuple[float, float]] = {}  # "sessions", "today" -> (median, limit)

    def over(self, first: int, last: int) -> tuple[list[float], list[int]]:
        """The values and the whys of the sets `first` to `last`; one that never came is why 8 if its number was due, and
        one its camera was not due in is neither."""
        seen = [one for s in range(first, last + 1)
                if (one := self.window.get(s, None if s % self.every else (None, 8))) is not None]
        return [v for v, _ in seen if v is not None], [why for v, why in seen if v is None]


class States:
    """The reference of C++ `States`."""

    def __init__(self, state_set: StateSet, usual: Usual, rate_hz: float, rig: SignalsRig):
        if not (_number(rate_hz) and rate_hz > 0):
            raise ValueError("rate_hz is not above 0")
        self.every = check_every(rig.every)
        away = state_set.looking_away
        if away and rig.calibration and not covers_screen(state_set.signals.rules[away.facing].polygon, rig.calibration):
            raise StatesError("looking_away.facing: the signal's area does not cover the whole screen", "looking_away.facing")
        self.set = state_set
        self.usual = usual
        self.rate_hz = float(rate_hz)
        self.drowsy_hold = holds(state_set.drowsy_hold_s * 1000, rate_hz)
        self.hold = holds(state_set.restless_hold_s * 1000, rate_hz)
        self.today_sets = holds(state_set.today_min * 60000, rate_hz)
        self.today_minutes = self.today_sets // self.hold
        self.most_minutes = max(MAX_MINUTES, self.today_minutes)
        self.sources = [_Source(m.name, m.settings, m, self.every[m.slot]) for m in state_set.movement]
        if state_set.shaking is not None:
            self.sources.append(_Source(SHAKING, state_set.shaking_settings, None, 1))
        for source in self.sources:
            kept = [o.minutes for s in usual.sessions[-state_set.sessions:] for o in s.sources
                    if o.name == source.name and o.settings == source.settings and o.minutes]
            if len(kept) == state_set.sessions:
                self._limit(source, "sessions", [m for minutes in kept for m in minutes])
        self.first: int | None = None
        self.last = 0
        self.closed_minutes = 0
        self.minute, self.minute_lab_us = -1, 0  # the last set's minute, and when it began (0 unknown)
        # Drowsy: the held state; its run's first set, sets of its kind and sets not due; the last set with an eye.
        self.drowsy, self.run, self.last_eye, self.drowsy_since = False, None, None, 0
        # Each eye as the last set its camera was due in had it: why it was not measured (0: it was), and closed.
        self.eyes = [(8, False)] * len(state_set.lids)
        self.restless, self.restless_since = False, 0
        # Looking away, as drowsy.
        self.faces = face_slots(state_set.signals.table)
        self.away_hold = holds(away.hold_s * 1000, rate_hz) if away else 0
        self.away, self.away_run, self.last_known, self.away_since = False, None, None, 0
        no_data = PageState(NOT_MEASURED, 8, 0, ())
        self.states = (no_data, no_data, no_data if away else PageState(NOT_MEASURED, 6, 0, ()))

    def now(self) -> tuple[PageState, PageState, PageState]:
        return self.states

    def close(self, day: str) -> Usual:
        """The usual with this session, `day` (YYYY-MM-DD), added."""
        if not _DAY.fullmatch(day):
            raise UsualError(f"the day {day!r} is not YYYY-MM-DD")
        sessions = self.usual.sessions
        sources = tuple(UsualSource(s.name, s.settings, tuple(s.minutes)) for s in self.sources if s.minutes)
        if sources:
            sessions += (UsualSession(day, sources),)
        return Usual(sessions[-self.set.sessions:])

    def step(self, record: Record) -> None:
        s = record.set
        if self.first is None:
            self.first = s
        elif s <= self.last:
            return
        self._minutes_before(s)
        for i, eye in enumerate(self.set.lids):  # a due set of its camera that never came: what it was is no longer known
            if any(n % self.every[eye.slot] == 0 for n in range(max(self.last + 1, s - self.every[eye.slot]), s)):
                self.eyes[i] = 8, False
        self.run = self._with_idle(self.run, s, self.drowsy_hold, [eye.slot for eye in self.set.lids])
        self.away_run = self._with_idle(self.away_run, s, self.away_hold, self.faces)
        self.last = s
        lab_us = max(record.mid_lab_ns // 1000, 0)
        minute, into = divmod(s - self.first, self.hold)
        if minute != self.minute:
            self.minute, self.minute_lab_us = minute, 0
        if not self.minute_lab_us and lab_us:  # told by its first set that knows lab time
            self.minute_lab_us = max(lab_us - math.floor(into * 1e6 / self.rate_hz), 0)
        for source in self.sources:
            source.window = {t: v for t, v in source.window.items() if t > s - self.hold}
            source.window[s] = self._movement(source, record) if source.movement else self._shaking(record)
        self._minutes_before(s + 1)
        self._make_today()
        self.states = (self._judge_drowsy(record, lab_us), self._judge_restless(lab_us),
                       self._judge_looking_away(record, lab_us) if self.set.looking_away else self.states[2])

    def _with_idle(self, run, s: int, hold: int, slots):
        """The run, with the sets that never came since the last one and that no camera was due in counted as not due. A gap
        longer than the hold ends every run."""
        if run is None or s - self.last > hold:
            return run
        return *run[:2], run[2] + sum(all(n % self.every[k] for k in slots) for n in range(self.last + 1, s))

    def _make_today(self) -> None:
        """Of each source's first kept minutes, once there are enough; made once."""
        if self.last - self.first + 1 < self.today_sets:
            return
        for source in self.sources:
            if not source.today_made and len(source.minutes) >= self.today_minutes:
                source.today_made = True
                self._limit(source, "today", source.minutes[: self.today_minutes])

    def _minutes_before(self, s: int) -> None:
        """Keeps every minute value whose last set is before `s`."""
        while (end := self.first + (self.closed_minutes + 1) * self.hold - 1) < s:
            for source in self.sources:
                values, missing = source.over(end - self.hold + 1, end)
                if values and len(values) >= len(missing) and len(source.minutes) < self.most_minutes:
                    if not source.minutes:
                        # A kept minute has sets, so it is the last set's.
                        source.start = self.closed_minutes, self.minute_lab_us
                    source.minutes.append(_median(values))
            self.closed_minutes += 1

    def _limit(self, source: _Source, which: str, minutes: list[float]) -> None:
        median = _median(minutes)
        if median > 0:
            mad = _median([abs(m - median) for m in minutes])
            source.usuals[which] = median, median + self.set.k * max(mad, self.set.spread_least * median)

    def _not_due(self, record: Record, slot: int) -> bool:
        return (len(record.keypoints) > slot and len(record.keypoints[slot]) == self.set.keypoints[slot]
                and int(record.status[slot]) == Status.NOT_DUE)

    # A camera's keypoints, or the lowest why they are not measured.
    def _read(self, record: Record, slot: int, indices, floor: float) -> tuple[list, int]:
        if len(record.keypoints) <= slot or len(record.keypoints[slot]) != self.set.keypoints[slot]:
            return [], 3
        why = _STATUS_WHY.get(int(record.status[slot]), 1)
        points = [tuple(float(v) for v in record.keypoints[slot][i]) for i in indices]
        if not why and not all(all(map(math.isfinite, p)) and p[2] >= floor for p in points):
            why = 7
        return points, why

    def _movement(self, source: _Source, record: Record) -> tuple[float | None, int] | None:
        m = source.movement
        if self._not_due(record, m.slot):
            return None
        points, why = self._read(record, m.slot, (*m.keypoints, *m.reference), m.floor)
        if why:
            return None, why
        *points, a, b = points
        reference = _distance(*a[:2], *b[:2])
        if not reference > 0:
            return None, 7
        s = record.set
        source.places = {t: p for t, p in source.places.items() if s - t <= holds(m.window_ms, self.rate_hz)}
        then = min(source.places, default=None)
        before = source.places.get(then)
        source.places[s] = tuple(points)
        if before is None:
            return None, 8
        seconds = (s - then) / self.rate_hz
        speeds = [_distance(p[0], p[1], q[0], q[1]) / seconds for p, q in zip(points, before)]
        return _median(speeds) / reference, 0

    def _shaking(self, record: Record) -> tuple[float | None, int]:
        if len(record.sound) != self.set.features:
            return None, 4
        level = float(record.sound[self.set.shaking])
        try:
            value = math.exp(level * DB_TO_LOG)
        except OverflowError:
            return None, 4
        return (value, 0) if math.isfinite(level) else (None, 4)

    def _judge_drowsy(self, record: Record, lab_us: int) -> PageState:
        s, below, due = record.set, [], False
        cameras: list[str] = []
        unseen: dict[str, int] = {}  # a camera with an eye not measured: its lowest why
        for i, eye in enumerate(self.set.lids):
            if self._not_due(record, eye.slot):
                continue
            due = True
            points, why = self._read(record, eye.slot, (eye.upper, eye.lower, *eye.reference), eye.floor)
            reference = 0.0 if why else _distance(*points[2][:2], *points[3][:2])
            if why or not reference > 0:
                self.eyes[i] = why or 7, False
            else:
                self.eyes[i] = 0, _distance(*points[0][:2], *points[1][:2]) / reference < self.set.ratio
        if not due:  # nothing is judged; a run's share is of the sets that were due
            if self.run:
                self.run = *self.run[:2], self.run[2] + 1
            return self.states[0]
        for eye, (why, closed) in zip(self.set.lids, self.eyes):
            if why:
                unseen[eye.camera] = min(unseen.get(eye.camera, why), why)
                continue
            below.append(closed)
            if eye.camera not in cameras:
                cameras.append(eye.camera)
        out = tuple(PageOut(camera, why) for camera, why in unseen.items() if camera not in cameras)
        if self.last_eye is not None and s - self.last_eye > self.drowsy_hold:
            self.drowsy, self.run, self.drowsy_since = False, None, 0
        if not below:
            return PageState(NOT_MEASURED, min(o.why for o in out), 0, (), out)
        self.last_eye = s
        closed = all(below)
        turning = closed != self.drowsy
        if not turning and not self.drowsy:
            self.run = None  # an open eye: the closed ones start over
        if turning:
            since, count, idle = self.run or (s, 0, 0)
            self.run = since, count + 1, idle
        if self.run and self.run[1] * 2 < s - self.run[0] + 1 - self.run[2]:
            self.run = (s, 1, 0) if turning else None
        if turning and s - self.run[0] >= self.drowsy_hold:
            self.drowsy, self.run = closed, None
            self.drowsy_since = lab_us if closed else 0
        if not self.drowsy:
            return PageState(OFF, 0, 0, (), out)
        return PageState(ON, 0, self.drowsy_since, tuple(PageSource(c, None, None) for c in cameras), out)

    def _judge_restless(self, lab_us: int) -> PageState:
        elapsed = self.last - self.first + 1
        passed, out, whys, known = [], [], [], []  # whys: of the sources lost; known: whether each other has a usual
        used, start = set(), (0, 0)  # start: of those judged by a today, the one that began latest
        for source in self.sources:
            first = max(self.first, self.last - self.hold + 1)
            values, missing = source.over(first, self.last)
            if not values or len(values) < len(missing):
                whys.append(min(missing, default=8))
                out.append(PageOut(source.name, whys[-1]))
                continue
            known.append(bool(source.usuals))
            if elapsed < self.hold or not source.usuals:
                out.append(PageOut(source.name, 8 if source.usuals else 9))
                continue
            used |= set(source.usuals)
            if "today" in source.usuals:
                start = max(start, source.start)
            value = _median(values)
            for against in ("sessions", "today"):
                if against in source.usuals:
                    median, limit = source.usuals[against]
                    if value > limit:
                        factor = value / median
                        passed.append(PageSource(source.name, against, factor if factor < MAX_FACTOR else None))
        self.restless_since = (self.restless_since if self.restless else lab_us) if passed else 0
        self.restless = bool(passed)
        if not used:
            return PageState(NOT_MEASURED, min(whys) if not known else 8 if any(known) else 9, 0, (), tuple(out))
        usual = tuple(said for against, said in (("sessions", "past"), ("today", "today")) if against in used)
        return PageState(ON if passed else OFF, 0, self.restless_since, tuple(passed), tuple(out), usual,
                         start[1] or None)

    def _judge_looking_away(self, record: Record, lab_us: int) -> PageState:
        s, away = record.set, self.set.looking_away
        rules = self.set.signals.rules
        if tuple(map(len, record.keypoints)) == self.set.keypoints and no_face_due(self.faces, record.status):
            if self.away_run:
                self.away_run = *self.away_run[:2], self.away_run[2] + 1
            return self.states[2]
        says, out, facing = [], [], False  # says: the signals that say it looks away
        for i in (away.facing, *away.turned):
            state, why = NOT_MEASURED, 8
            if len(record.signals) == len(rules):
                state, why = record.signals[i].state, record.signals[i].why or 8
            if state == NOT_MEASURED:
                out.append(PageOut(rules[i].name, why))
            elif state == (OFF if i == away.facing else ON):
                says.append(PageSource(rules[i].name, None, None))
            elif i == away.facing:
                facing = True
        if self.last_known is not None and s - self.last_known > self.away_hold:
            self.away, self.away_run = False, None
        if not says and not facing:
            return PageState(NOT_MEASURED, min(o.why for o in out), 0, (), tuple(out))
        self.last_known = s
        if not says:  # facing the screen ends it at once
            self.away, self.away_run = False, None
        elif not self.away:
            since, count, idle = self.away_run or (s, 0, 0)
            self.away_run = since, count + 1, idle
            if (count + 1) * 2 < s - since + 1 - idle:
                self.away_run = s, 1, 0
            if s - self.away_run[0] >= self.away_hold:
                self.away, self.away_run, self.away_since = True, None, lab_us
        if not self.away:
            return PageState(OFF, 0, 0, (), tuple(out))
        return PageState(ON, 0, self.away_since, tuple(says), tuple(out))
