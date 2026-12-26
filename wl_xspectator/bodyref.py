"""Heartbeats and breaths, the slow reference (`docs/contracts/beats-and-breaths.md`): a sensor's file, the test for the box's
time code, the filter that undoes a sensor's circuit, and the finder that marks each beat and each start of a breath in and
out. The C++ must give the same events and spans.

`find(volts, rate_hz, facts, settings, barcode, gaps)` gives the events, `spans(...)` what was measured and what not, and why.
Everything is judged in the order of the samples, from fixed buffers, so that it can be done live.
"""

from __future__ import annotations

import math
import tomllib
from collections import deque
from dataclasses import dataclass
from enum import IntEnum
from pathlib import Path

import numpy as np

# ---- A sensor's file ------------------------------------------------------------------------------------------------

_NUMBERS = ("gain", "delay_ms", "delay_error_ms", "band_low_hz", "band_high_hz", "volts_low", "volts_high")
_LISTS = ("zeros_hz", "poles_hz")
_KEYS = ("name", *_NUMBERS, *_LISTS)


class SensorError(ValueError):
    """A sensor's file that cannot be used. The message starts with the file; `key` names the key."""

    def __init__(self, message: str, key: str = ""):
        super().__init__(message)
        self.key = key


@dataclass(frozen=True)
class SensorFacts:
    name: str
    gain: float
    zeros_hz: tuple[float, ...]
    poles_hz: tuple[float, ...]
    delay_ms: float
    delay_error_ms: float
    band_low_hz: float
    band_high_hz: float
    volts_low: float
    volts_high: float
    pole_pairs_hz: tuple[tuple[float, float], ...] = ()  # (real, imaginary), each standing for the pair


def _number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def load_sensor(path: str | Path) -> SensorFacts:
    """`sensors/<name>.toml`. Raises SensorError naming the file and the key."""

    def fail(key, why):
        raise SensorError(f"{path}: {key}: {why}", key)

    try:
        values = tomllib.loads(Path(path).read_bytes().decode())
    except (OSError, UnicodeDecodeError):
        raise SensorError(f"{path}: cannot be read") from None
    except tomllib.TOMLDecodeError as e:
        raise SensorError(f"{path}: cannot be read as TOML: {e}") from None
    for key in _KEYS:
        if key not in values:
            fail(key, "is missing")
    for key in sorted(values):
        if key not in _KEYS and key != "pole_pairs_hz":
            fail(key, "is unknown")
    if not isinstance(values["name"], str) or not values["name"]:
        fail("name", "is not a name")
    for key in _NUMBERS:
        if not _number(values[key]) or values[key] < 0:
            fail(key, "is not a number, 0 or more")
    if values["gain"] == 0:
        fail("gain", "is not above 0")
    for key in _LISTS:
        if not isinstance(values[key], list) or not all(_number(v) and v >= 0 for v in values[key]):
            fail(key, "is not a list of numbers, 0 or more")
    if 0 in values["poles_hz"]:
        fail("poles_hz", "has a pole at 0 Hz: its output would never settle")
    pairs = values.get("pole_pairs_hz", [])
    if not isinstance(pairs, list) or not all(isinstance(p, list) and len(p) == 2 and all(map(_number, p)) and p[0] < 0 < p[1]
                                              for p in pairs):
        fail("pole_pairs_hz", "is not a list of [real below 0, imaginary above 0]")
    if not values["band_low_hz"] < values["band_high_hz"]:
        fail("band_high_hz", "is not above band_low_hz")
    if not values["volts_low"] < values["volts_high"]:
        fail("volts_high", "is not above volts_low")
    return SensorFacts(values["name"], *(float(values[k]) for k in ("gain",)),
                       *(tuple(map(float, values[k])) for k in _LISTS),
                       *(float(values[k]) for k in _NUMBERS[1:]), tuple((float(a), float(b)) for a, b in pairs))


def response(facts: SensorFacts, hz) -> np.ndarray:
    """The circuit's response at each of `hz`, volts for one unit of what the sensor feels."""
    f = np.asarray(hz, float)
    h = np.full(f.shape, facts.gain, complex)
    for z in facts.zeros_hz:
        h = h * (1j * f if z == 0 else 1 + 1j * f / z)
    for p in facts.poles_hz:
        h = h / (1 + 1j * f / p)
    for a, b in facts.pole_pairs_hz:
        size = a * a + b * b
        h = h / (1 - f * f / size - 2j * a * f / size)
    return h


# ---- The time code --------------------------------------------------------------------------------------------------

BARCODE_SWING_V = 1.0


class BarcodeAlive:
    """Whether a time code is running on a line, as C++'s `BarcodeAlive` says it."""

    def __init__(self, rate_hz: float, quiet_ms: float):
        for name, value in (("rate_hz", rate_hz), ("quiet_ms", quiet_ms)):
            if not (math.isfinite(value) and value > 0):
                raise ValueError(f"{name}: is not above 0")
        self._quiet = math.ceil(quiet_ms * rate_hz / 1000)
        self._since = 0
        self._low = self._high = self._last = 0.0
        self._started = False
        self.alive = False

    def block(self, volts) -> np.ndarray:
        """The line's next samples; whether the code was alive as of each."""
        out = np.zeros(len(volts), bool)
        quiet, since, alive, started = self._quiet, self._since, self.alive, self._started
        low, high, last = self._low, self._high, self._last
        for i, v in enumerate(np.asarray(volts, np.float32).astype(np.float64).tolist()):
            crossed = False
            if math.isfinite(v):
                if not started:
                    low = high = last = v
                    started = True
                if v < low:
                    low = v
                if v > high:
                    high = v
                middle = (low + high) / 2
                crossed = high - low >= BARCODE_SWING_V and (last > middle) != (v > middle)
                last = v
            if crossed:
                alive, since = True, 0
            else:
                since += 1
                if since >= quiet:
                    alive, since = False, 0
                    low = high = last
            out[i] = alive
        self._since, self.alive, self._started = since, alive, started
        self._low, self._high, self._last = low, high, last
        return out


# ---- Undoing the circuit --------------------------------------------------------------------------------------------

STEP_HZ = 1000  # the samples are averaged down to this many a second
HALF_STEP, HALF_MOST = 50, 2000  # the filter's half length, by which all is found late, is a multiple of the first, at most the second
UNDONE_WITHIN = 0.05
CALM = 0.01  # how much the filter's own size counts beside its fit, so that it makes little of noise


def target(facts: SensorFacts, hz) -> np.ndarray:
    """What circuit and filter are to give together, but for the filter's delay: 1 in the band, smoothly to 0 below it (at
    0 Hz) and above it (at twice its upper edge). A band from 0 Hz has nothing below it."""
    f = np.asarray(hz, float)
    low, high = facts.band_low_hz, facts.band_high_hz
    t = np.ones(f.shape)
    if low > 0:
        t = np.where(f < low, (1 - np.cos(np.pi * f / low)) / 2, t)
    return np.where(f >= 2 * high, 0.0, np.where(f > high, (1 + np.cos(np.pi * (f - high) / high)) / 2, t))


def _fit(facts: SensorFacts, half: int) -> tuple[np.ndarray, float]:
    """The filter of `half` samples each way, and the most it misses the target by within the band."""
    m = np.arange(-half, half + 1)
    window = np.cos(np.pi * m / (2 * (half + 1))) ** 2
    step = STEP_HZ / (2 * (half + 1))  # Hz between the waves the filter is made of
    waves = math.ceil(2 * facts.band_high_hz / step)
    grid = np.arange(math.ceil(8 * facts.band_high_hz / step) + 1) * step / 2
    h = response(facts, grid)
    size = np.abs(h) ** 2
    weight = size + CALM**2 * size.max()
    aim = target(facts, grid) * h  # |h|^2 times the real and the turned imaginary part of target / h
    filter_ = np.zeros(len(m))
    for wave, first, side in ((np.cos, 0, aim.real), (np.sin, 1, aim.imag)):
        k = np.arange(first, waves + 1)
        made = window[:, None] * wave(2 * np.pi * np.outer(m, k) * step / STEP_HZ)
        a = wave(2 * np.pi * np.outer(grid, m) / STEP_HZ) @ made
        square = (a.T * weight) @ a
        square[np.diag_indices(len(k))] += 1e-12 * np.trace(square)
        filter_ += made @ np.linalg.solve(square, a.T @ side)
    f = facts.band_low_hz + (facts.band_high_hz - facts.band_low_hz) * np.arange(401) / 400
    got = np.exp(-2j * np.pi * np.outer(f, m) / STEP_HZ) @ filter_ * response(facts, f)
    return filter_, float(np.abs(got - 1).max())


def undo(facts: SensorFacts) -> np.ndarray:
    """The filter that undoes the sensor's circuit, the shortest that does it within `UNDONE_WITHIN` over the band. Raises
    SensorError when none does."""
    if facts.zeros_hz.count(0) > (facts.band_low_hz > 0):
        raise SensorError(f"{facts.name}: band_low_hz: the circuit passes nothing at 0 Hz, which cannot be undone in this band",
                          "band_low_hz")
    for half in range(HALF_STEP, HALF_MOST + 1, HALF_STEP):
        filter_, missed = _fit(facts, half)
        if missed <= UNDONE_WITHIN:
            return filter_
    raise SensorError(f"{facts.name}: band_low_hz: the circuit cannot be undone within {UNDONE_WITHIN:.0%} over its band",
                      "band_low_hz")


# ---- Finding beats and breaths --------------------------------------------------------------------------------------

NOT_MEASURED_V = -4.90
LAST = 8  # rises, intervals and quiet stretches that count; events before the first is sent
OUTSIDE = 3  # this many of the last eight intervals outside the allowed rates are `unsteady`
PERIODS = 5  # the prediction's step is the median of this many intervals
MISSES = 10  # the prediction's error is over this many
AHEAD = 24  # the most beats ahead that a moment is predicted
CORNER = 0.25  # a breath in sets in where the slope was last at most this share of its steepest


class Kind(IntEnum):
    BEAT = 1
    BREATH_IN = 2
    BREATH_OUT = 3


class Why(IntEnum):
    NONE = 0
    CARD = 1
    SENTINEL = 2
    NO_BARCODE = 3
    FLAT = 4
    CLIPPED = 5
    UNSTEADY = 6
    STARTING = 7


@dataclass(frozen=True)
class Settings:
    """What the console sets for one sensor; no number here has a default."""

    kinds: tuple[Kind, ...]  # (BEAT,) or (BREATH_IN, BREATH_OUT)
    slowest: float  # a minute
    fastest: float  # a minute
    rise_least: float  # a smaller rise is none, in the sensor's units
    jump: float  # further outside the usual lows and highs than this many usual rises is no pulse and no breath
    quiet_ms: float  # the stretch before a foot whose noise is measured
    barcode_quiet_ms: float

    def __post_init__(self):
        if self.kinds not in ((Kind.BEAT,), (Kind.BREATH_IN, Kind.BREATH_OUT)):
            raise ValueError("kinds: are not a beat alone, or a breath in and out")
        for name in ("slowest", "fastest", "rise_least", "jump", "quiet_ms", "barcode_quiet_ms"):
            if not (math.isfinite(getattr(self, name)) and getattr(self, name) > 0):
                raise ValueError(f"{name}: is not above 0")
        if not self.slowest < self.fastest:
            raise ValueError("fastest: is not above slowest")

    @property
    def longest(self) -> int:
        """Samples between two at the slowest rate."""
        return math.ceil(60 * STEP_HZ / self.slowest)

    @property
    def shortest(self) -> int:
        return math.floor(60 * STEP_HZ / self.fastest)


@dataclass(frozen=True)
class Predicted:
    time_s: float
    error_ms: float


@dataclass(frozen=True)
class Event:
    kind: Kind
    number: int  # of its kind, from 0
    time_s: float
    error_ms: float
    found_s: float  # the time of the last sample it took to find it
    period_ms: float  # the median of the last five intervals
    next_s: float | None  # none until ten predictions were judged
    next_error_ms: float | None
    one_missed: bool


@dataclass(frozen=True)
class Span:
    """What was said while the samples from `start_s` to before `end_s` came in (NONE: measured)."""

    start_s: float
    end_s: float
    why: Why


class _Rises:
    """One kind's finder: the feet of the rises of `sign` times the signal, since the last gap."""

    def __init__(self, kind: Kind, settings: Settings, first: int, low: float, high: float):
        """The signal's range over the longest interval, which has just passed, stands in for the usual rise."""
        self.kind, self.s = kind, settings
        self.sign = -1.0 if kind is Kind.BREATH_IN else 1.0
        self.quiet = max(2, math.ceil(settings.quiet_ms * STEP_HZ / 1000))
        self.rises, self.lows, self.tops = deque(maxlen=LAST), deque(maxlen=LAST), deque(maxlen=LAST)
        self.outside, self.noises = deque(maxlen=LAST), deque(maxlen=LAST)
        self.intervals = deque(maxlen=PERIODS)
        self.feet = deque(maxlen=MISSES + AHEAD + 2)  # (foot, the median interval as of it; none for the first)
        self.count = 0
        self.counted_at = first
        self.stretch, self.first, self.usual_slope = None, first, math.inf
        self.least = max(settings.rise_least, (high - low) / 2)
        self.floor, self.ceiling = -math.inf, math.inf
        self.low, self.lowest, self.slope, self.steep, self.there = math.inf, first, 0.0, first, 0.0
        self.top = None  # the highest since a rise was found, until the signal has fallen from it; none while one is sought
        self.kept = True

    def step(self, y, n: int) -> str | None:
        """The sample n of the signal. What it completed: a "rise", one too "early", a "jump", or nothing."""
        v = self.sign * y[n]
        if v < self.floor or v > self.ceiling:
            return "jump"
        if self.top is not None:
            self.top = max(self.top, v)
            if self.top - v <= self.least:
                return None
            if self.kept:
                self._usual(self.low, self.top)
            self.top, self.low, self.slope, self.lowest = None, v, 0.0, n
            return None
        if v < self.low:
            self.low, self.slope, self.lowest = v, 0.0, n
            return None
        if n - 2 < self.first:
            return None
        slope = (v - self.sign * y[n - 2]) / 2
        if slope > self.slope:
            self.slope, self.steep, self.there = slope, n - 1, self.sign * y[n - 1]
        if v - self.low <= self.least or slope >= self.slope / 2:
            return None
        steepest, self.top = self.slope, v
        level = self.low
        if self.kind is Kind.BREATH_IN:  # in the pause before it the air at the probe already cools a little
            corner = self.steep - 1
            while corner > self.lowest and self.sign * (y[corner + 1] - y[corner - 1]) / 2 > CORNER * steepest:
                corner -= 1
            level = self.sign * y[corner]
        foot = self.steep - (self.there - level) / steepest
        self.kept = not self.count or foot - self.feet[-1][0] >= self.s.shortest
        if not self.kept:
            self.outside.append(True)
            return "early"
        if self.count:
            interval = foot - self.feet[-1][0]
            self.outside.append(interval > self.s.longest)
            self.intervals.append(interval)
        self.count += 1
        self.counted_at = n
        self.feet.append((foot, float(np.median(self.intervals)) if self.intervals else None))
        self.usual_slope = steepest
        end = math.floor(foot) + 1
        if end - self.quiet < self.first:
            return "rise"
        stretch = np.array(y[end - self.quiet : end])
        stretch -= stretch.mean()
        if self.stretch is not None:
            self.noises.append(float(np.mean((stretch - self.stretch) ** 2)) / 2)
        self.stretch = stretch
        return "rise"

    def _usual(self, low: float, top: float) -> None:
        self.rises.append(top - low)
        self.lows.append(low)
        self.tops.append(top)
        rise = float(np.median(self.rises))
        self.least = max(self.s.rise_least, rise / 2)
        self.floor = float(np.median(self.lows)) - self.s.jump * rise
        self.ceiling = float(np.median(self.tops)) + self.s.jump * rise

    def noise_ms(self) -> float:
        """How far noise moves the foot: at the lowest value and at the steepest place alike."""
        return math.sqrt(2 * float(np.median(self.noises))) / self.usual_slope * 1000 / STEP_HZ

    def missed(self, ahead: int, phase: float) -> float | None:
        """What the last ten predictions of the moment `phase` after the foot `ahead` beats on missed, RMS, in samples."""
        feet = list(self.feet)
        last = len(feet) - 1 - ahead - (phase > 0)
        if last - MISSES + 1 < 0 or feet[last - MISSES + 1][1] is None:
            return None
        total = 0.0
        for i in range(last - MISSES + 1, last + 1):
            foot, period = feet[i]
            miss = (1 - phase) * (foot + ahead * period - feet[i + ahead][0])
            if phase > 0:
                miss += phase * (foot + (ahead + 1) * period - feet[i + ahead + 1][0])
            total += miss * miss
        return math.sqrt(total / MISSES)

    def at(self, phase: float, after: float) -> tuple[float, float] | None:
        """The first moment `phase` of a beat after `after`, and its error, in samples."""
        foot, period = self.feet[-1]
        if period is None:
            return None
        ahead = max(0, math.floor((after - foot) / period - phase) + 1)
        if ahead > AHEAD:
            return None
        missed = self.missed(ahead, phase)
        return None if missed is None else (foot + (ahead + phase) * period, missed)


class BodyRef:
    """One sensor's recording, judged in order: `events`, `spans`, and `at` as it stood when the last sample had come."""

    def __init__(self, volts, rate_hz: float, facts: SensorFacts, settings: Settings, barcode, gaps):
        group = round(rate_hz / STEP_HZ)
        if group < 1 or group * STEP_HZ != rate_hz:
            raise ValueError(f"rate_hz: is not a whole multiple of {STEP_HZ}")
        self.rate, self.group, self.facts, self.s = rate_hz, group, facts, settings
        self.filter = undo(facts)
        self.half = len(self.filter) // 2
        self.events: list[Event] = []
        self.changes: list[tuple[int, Why]] = []
        self.finders: list[_Rises] = []
        self.before: Kind | None = None  # the kind of the last rise counted
        self.sent = {kind: 0 for kind in settings.kinds}
        volts = np.asarray(volts, np.float32).astype(np.float64)
        n = len(volts) // group
        self.n = n
        self._averages(volts[: n * group].reshape(n, group), np.asarray(barcode)[: n * group], gaps)
        edges = [0, *(np.flatnonzero(np.diff(self.why_in)) + 1).tolist(), n]
        for a, b in zip(edges, edges[1:]):
            if self.why_in[a]:
                self._say(a, Why(int(self.why_in[a])))
            else:
                self._say(a, Why.STARTING)
                self._stretch(a, b)
        ends = [*(at for at, _ in self.changes[1:]), n]
        self.spans = [Span(a / STEP_HZ, b / STEP_HZ, why) for (a, why), b in zip(self.changes, ends)]

    def _averages(self, volts, barcode, gaps) -> None:
        lost = np.zeros(volts.shape, bool)
        for a, b in gaps:
            lost.reshape(-1)[max(a, 0) : b] = True
        alive = np.zeros(lost.size, bool)
        code = BarcodeAlive(self.rate, self.s.barcode_quiet_ms)
        here = ~lost.reshape(-1)
        alive[here] = code.block(barcode[here])
        last = alive.reshape(volts.shape)[:, -1]
        with np.errstate(invalid="ignore"):
            clipped = ((volts <= self.facts.volts_low) | (volts >= self.facts.volts_high)).any(1)
            dead = (~(volts > NOT_MEASURED_V)).any(1)
        why = np.zeros(self.n, np.int8)
        for bad, reason in ((clipped, Why.CLIPPED), (~last, Why.NO_BARCODE), (dead, Why.SENTINEL), (lost.any(1), Why.CARD)):
            why[bad] = reason
        self.why_in = why
        self.x = np.where(why == 0, volts.mean(1), 0.0)

    def seconds(self, n: float) -> float:
        """The time of the averaged sample n, the sensor's delay taken off."""
        return (n * self.group + (self.group - 1) / 2) / self.rate - self.facts.delay_ms / 1000

    def _say(self, at: int, why: Why) -> None:
        if self.changes and self.changes[-1][0] == at:
            self.changes.pop()
        if not self.changes or self.changes[-1][1] is not why:
            self.changes.append((at, why))

    def _stretch(self, a: int, b: int) -> None:
        """Input samples a to b, none missing."""
        self.start, half = a, self.half
        if b - a < 2 * half + 1:
            return
        y = np.zeros(b - a)  # y[i] belongs to input sample a + i; it is known once a + i + half has come
        y[half : b - a - half] = np.convolve(self.x[a:b], self.filter, "valid")
        y = y.tolist()
        first, learning = half, True
        for i in range(half, b - a - half):
            now, steps = a + i + half, (i,)
            if learning:
                if i - first + 1 < self.s.longest:
                    continue
                low, high = min(y[first : i + 1]), max(y[first : i + 1])
                if high - low < self.s.rise_least:
                    self._say(now, Why.FLAT)
                    first = i + 1
                    continue
                self.finders = [_Rises(kind, self.s, first, low, high) for kind in self.s.kinds]
                self.before = None
                learning, steps = False, range(first, i + 1)  # the window itself is judged first, all at once
            for j in steps:
                why = self._judge(y, j, now)
                if why is not None:
                    self._say(now, why)
                    learning, first = True, i + 1
                    break

    def _judge(self, y, i: int, now: int) -> Why | None:
        """The sample i of the signal. Why everything starts afresh after it, if it does."""
        for finder in self.finders:
            done = finder.step(y, i)
            if done == "jump" or (done and sum(finder.outside) >= OUTSIDE):
                return Why.UNSTEADY
            if done == "rise":
                self._counted(finder, now)
            elif i - finder.counted_at > self.s.longest:
                return Why.FLAT
        return None

    def _counted(self, finder: _Rises, now: int) -> None:
        missed, self.before = finder.kind is self.before and len(self.finders) > 1, finder.kind
        ready = all(f.count >= LAST for f in self.finders)
        self._say(now, Why.NONE if ready else Why.STARTING)
        if not ready:
            return
        foot, period = finder.feet[-1]
        found = ((now + 1) * self.group - 1) / self.rate
        next_ = self._at(finder, 0.0, found)
        self.events.append(Event(
            finder.kind, self.sent[finder.kind], self.seconds(self.start + foot),
            math.hypot(finder.noise_ms(), self.facts.delay_error_ms), found, period * 1000 / STEP_HZ,
            None if next_ is None else next_.time_s, None if next_ is None else next_.error_ms,
            missed))
        self.sent[finder.kind] += 1

    def _at(self, finder: _Rises, phase: float, after_s: float) -> Predicted | None:
        after = ((after_s + self.facts.delay_ms / 1000) * self.rate - (self.group - 1) / 2) / self.group - self.start
        found = finder.at(phase, after)
        if found is None:
            return None
        return Predicted(self.seconds(self.start + found[0]),
                         math.hypot(found[1] * 1000 / STEP_HZ, self.facts.delay_error_ms))

    def at(self, phase: float, after_s: float) -> Predicted | None:
        """The first moment after `after_s` that is `phase` of the way from one beat to the next, or from one start of a breath
        in to the next. None while not measured, before ten predictions were judged, and more than `AHEAD` beats on."""
        if not 0 <= phase < 1:
            raise ValueError("phase: is not from 0 to below 1")
        return self._at(self.finders[0], phase, after_s) if self.changes[-1][1] is Why.NONE else None


def find(volts, rate_hz: float, facts: SensorFacts, settings: Settings, barcode, gaps=()) -> list[Event]:
    """The beats, or the starts of breaths, in the order they were found."""
    return BodyRef(volts, rate_hz, facts, settings, barcode, gaps).events


def spans(volts, rate_hz: float, facts: SensorFacts, settings: Settings, barcode, gaps=()) -> list[Span]:
    """What was said of the sensor from the first sample to the last: measured (`Why.NONE`), or why not."""
    return BodyRef(volts, rate_hz, facts, settings, barcode, gaps).spans
