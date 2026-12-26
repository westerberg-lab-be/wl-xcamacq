"""A simulated pulse clip and breath probe: what the acquisition card's PULSE, BREATH and BARCODE_RAW would give during a
simulated session, with the true time of every heartbeat and every breath (`docs/contracts/beats-and-breaths.md`).

`draw(script, pulse, breath, daq, seconds, seed)` gives a `Body`: the channels' volts, the true times, and the frames that
were lost. The steps, each at its place in the chain:
1. when beats and breaths come: the script's rates, the heart faster while the animal breathes in, and chance;
2. the clean waves, `FINE_HZ` a second: the light at the ear, and the temperature of the air at the probe;
3. what disturbs them there: drift, small and large movement, light of the lamps, juice on the probe, the clip on the chair;
4. the sensor's circuit, by its file's zeros and poles, and its delay;
5. the voltage: a resting level, the sensor's end stops, hum, noise, the card's steps, and what the sync box sends.

**`pulse` and `breath` are the sensors as they really are.** A test that gives the finder a file that differs (another
`delay_ms`, say) has a sensor whose file is wrong by that much.

**The true times.** A beat's is the foot of its clean wave, before any disturbance: where the tangent at the steepest rise
meets the lowest value before it. A breath's are the moments the air starts to flow in and to flow out.

**A simulation, not a recording.** No wave of a macaque was at hand. What comes from the research note
(`docs/research/2026-12-25-devices-pulse-breath.md`) says so; everything else is ASSUMED, and none of it was chosen to meet a limit.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from wl_xspectator.bodyref import SensorFacts
from wl_xspectator.simsound import GROUND, SENTINEL_NOISE_V, SENTINEL_V, DaqFacts

FINE_HZ = 2000  # the waves are drawn at this rate and read between its samples at the card's
KINDS = ("movement", "juice", "clip_off", "lamp", "sentinel", "box_off", "lost")

# The heart (ASSUMED but where a source is named)
SINUS = 0.04  # the heart's rate goes up and down by this share as the animal breathes in and out
BEAT_CHANCE = 0.02  # each interval's own chance, a share of it, SD
TOP_S = 0.090  # the wave's top comes this long after it starts, at REFERENCE_S between beats
REFERENCE_S = 0.46  # 130 beats a minute, the resting rate in the note's source 33; the wave shortens as sqrt(interval)
SECOND, SECOND_S = 0.50, 0.250  # the second wave, after the notch: its height, and when its top comes
SHARP, SECOND_SHARP = 5.0, 12.0  # how narrow the two are, so that a notch lies between them at every rate
HEIGHT_CHANCE, HEIGHT_SLOW, HEIGHT_BREATH = 0.05, 0.20, 0.10  # a wave's height: each beat's own; slow; with the breath
PULSE_DRIFT, PULSE_BREATH = 0.5, 0.15  # the light's slow drift (SD) and its sway with the breath, in wave heights
SLOW_S = 20.0  # how long a slow change lasts
PULSE_TREMOR = 0.03  # small movement that is always there, in wave heights, RMS

# The breath
BREATH_CHANCE = 0.10  # each breath's length, SD, a share of it
IN_SHARE, OUT_SHARE = 0.40, 0.45  # of a breath; the rest is a pause
SWING_C, DEPTH_CHANCE = 3.0, 0.15  # the air's swing at the probe; how much of it a shallow breath in falls short, SD
COOL_S, WARM_S, STILL_S = 0.03, 0.08, 1.0  # how fast the air and the probe's skin follow: cooling, warming, no flow
BREATH_DRIFT, BREATH_TREMOR = 0.5, 0.05  # degrees C: slow, SD, and drafts, RMS

# What a script's event does at size 1
MOVE_PULSE, MOVE_BREATH = 0.5, 0.4  # wave heights and degrees C, RMS
MOVE_HZ = (0.5, 6.0)
JUICE_C, JUICE_DRY_S, JUICE_HIT_S = 3.0, 1.5, 0.02  # a drop cools the probe this far below the air breathed in; dries
LAMP_PULSE, LAMP_BREATH, LAMP_HZ = 0.3, 0.5, 100.0  # light in wave heights, steady and flashing; warmth in degrees C

# The voltage
PULSE_REST_V, BREATH_REST_V = 2.5, 2.0  # the note: the pulse's output is centered on half its supply. The breath's: ASSUMED
NOISE_V, HUM_V, HUM_HZ = 0.005, 0.010, 50.0  # each sample's noise, RMS; the mains' hum, amplitude
CODE_V = 5.0  # the time code's high (5 V logic)
CARD_STEPS = 65536  # 16 bits over the card's range


@dataclass(frozen=True)
class Event:
    """Something that happens from `start_s` until `end_s`, `size` times as strong as this module's usual.

    `movement`: the animal moves, both signals. `juice`: a drop lands on the probe at `start_s`; it dries by itself, and
    `end_s` says until when the probe counts as wet. `clip_off`: the clip lies on the chair. `lamp`: lamp light leaks into
    the clip and warms the probe. `sentinel`: the box sends -5.0 V for both. `box_off`: every channel reads 0 V, the time
    code too. `lost`: the card's blocks of that time never came.
    """

    kind: str
    start_s: float
    end_s: float
    size: float = 1.0

    def __post_init__(self):
        if self.kind not in KINDS:
            raise ValueError(f"kind {self.kind}: not one of {', '.join(KINDS)}")
        if not all(map(math.isfinite, (self.start_s, self.end_s, self.size))):
            raise ValueError(f"{self.kind}: its numbers are not finite")
        if not 0 <= self.start_s < self.end_s:
            raise ValueError(f"{self.kind}: its times are not 0 or more, ending after they start")
        if self.size <= 0:
            raise ValueError(f"{self.kind}: size is not above 0")


@dataclass(frozen=True)
class Script:
    """`heart` and `breath` are (seconds, a minute) points, with straight lines between: a jump is two points close
    together. `plain`: no chance, no drift and no noise of any kind, for looking at the waves alone."""

    heart: tuple[tuple[float, float], ...] = ((0.0, 130.0),)
    breath: tuple[tuple[float, float], ...] = ((0.0, 40.0),)
    events: tuple[Event, ...] = ()
    plain: bool = False

    def __post_init__(self):
        for name in ("heart", "breath"):
            points = getattr(self, name)
            if not points or any(b[0] <= a[0] for a, b in zip(points, points[1:])):
                raise ValueError(f"{name}: is not one point or more, each later than the one before")
            if any(not math.isfinite(rate) or rate <= 0 for _, rate in points):
                raise ValueError(f"{name}: a rate is not above 0")


@dataclass
class Body:
    volts: dict[str, np.ndarray]  # float32 by channel: BARCODE_RAW and those of PULSE, BREATH and GROUND the card lists
    beats_s: np.ndarray  # the true foot of every pulse wave, the clip on or off
    breath_in_s: np.ndarray
    breath_out_s: np.ndarray
    gaps: tuple[tuple[int, int], ...]  # frames that never came, from and before; NaN in `volts`

    @property
    def breaths_s(self) -> np.ndarray:
        """Every start of a breath in and out, in order."""
        return np.sort(np.concatenate([self.breath_in_s, self.breath_out_s]))


def standard(seconds: float, seed: int) -> Script:
    """The standard session. The heart wanders between 110 and 180 beats a minute and the breath between 28 and 50 (the
    note: 120 to 180 awake, 130 to 140 at rest; 30 to 50 breaths), a new point every 20 s; once, for 30 s, the heart jumps
    to 200 within a second. The animal moves about once a minute, for 0.5 to 2.5 s. Every 150 s a drop of juice lands on
    the probe."""
    rng = np.random.default_rng([seed, 11])
    at = np.arange(0.0, seconds + 20.0, 20.0)
    heart = [(float(t), float(r)) for t, r in zip(at, rng.uniform(110.0, 180.0, len(at)))]
    breath = tuple((float(t), float(r)) for t, r in zip(at, rng.uniform(28.0, 50.0, len(at))))
    if seconds >= 120:
        jump = float(rng.uniform(0.3, 0.7) * seconds)
        level = float(np.interp(jump, *zip(*heart)))
        heart = [p for p in heart if not jump <= p[0] <= jump + 32.0]
        heart += [(jump, level), (jump + 1.0, 200.0), (jump + 30.0, 200.0), (jump + 32.0, 150.0)]
        heart.sort()
    events = []
    t = float(rng.exponential(60.0))
    while t < seconds - 3:
        length = float(rng.uniform(0.5, 2.5))
        events.append(Event("movement", t, t + length, float(rng.uniform(0.3, 1.5))))
        t += length + float(rng.exponential(60.0))
    for t in np.arange(100.0, seconds - 10, 150.0) + rng.uniform(0, 10):
        events.append(Event("juice", float(t), float(t) + 5.0))
    return Script(tuple(heart), breath, tuple(events))


# ---- When beats and breaths come ------------------------------------------------------------------------------------


def _rate(points, t: float) -> float:
    return float(np.interp(t, *zip(*points)))


def _breaths(script: Script, seconds: float, rng) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """When each breath in starts, when each breath out does, and when its air stops; from before 0 to after the end."""
    starts, t = [], -10.0
    while t < seconds + 10.0:
        starts.append(t)
        length = 60.0 / _rate(script.breath, t)
        t += length * (1.0 if script.plain else float(np.clip(rng.normal(1.0, BREATH_CHANCE), 0.6, 1.4)))
    starts = np.array(starts)
    length = np.diff(starts, append=t)
    return starts, starts + IN_SHARE * length, starts + (IN_SHARE + OUT_SHARE) * length


def _beats(script: Script, seconds: float, starts: np.ndarray, rng) -> np.ndarray:
    """When each beat's wave starts, before its true foot is measured on the wave."""
    out, t = [], -5.0
    while t < seconds + 5.0:
        out.append(t)
        rate = _rate(script.heart, t)
        if not script.plain:
            i = int(np.searchsorted(starts, t, "right")) - 1
            phase = (t - starts[i]) / (starts[i + 1] - starts[i]) if i + 1 < len(starts) else 0.0
            rate *= (1 + SINUS * math.sin(2 * math.pi * phase)) * float(np.clip(rng.normal(1.0, BEAT_CHANCE), 0.9, 1.1))
        t += 60.0 / rate
    return np.array(out)


# ---- The clean waves ------------------------------------------------------------------------------------------------


def _bump(u: np.ndarray, power: float) -> np.ndarray:
    """1 high at u = 1, 0 at and before u = 0."""
    u = np.maximum(u, 0.0)
    return (u * np.exp(1.0 - u)) ** power


def _pulse_wave(t: np.ndarray, onsets: np.ndarray, heights: np.ndarray) -> np.ndarray:
    """Waves about 1 high, each a first wave, a notch and a second, lower one, added where they overlap."""
    wave = np.zeros(len(t))
    lengths = np.diff(onsets, append=2 * onsets[-1] - onsets[-2])
    lengths = np.r_[lengths[:1], lengths[:-1]]  # a wave is shaped by the interval before it
    for onset, height, length in zip(onsets, heights, lengths):
        scale = math.sqrt(length / REFERENCE_S)
        first = max(0, math.ceil((onset - t[0]) * FINE_HZ))
        last = min(len(t), first + int(2.0 * FINE_HZ))
        if last <= first:
            continue
        u = (t[first:last] - onset) / scale
        wave[first:last] += height * (_bump(u / TOP_S, SHARP) + SECOND * _bump(u / SECOND_S, SECOND_SHARP))
    return wave


def _feet(t: np.ndarray, wave: np.ndarray, onsets: np.ndarray) -> np.ndarray:
    """Each wave's foot: the tangent at its steepest rise, met with the lowest value before it."""
    slope = np.gradient(wave) * FINE_HZ
    feet = []
    for onset in onsets:
        i = round((onset - t[0]) * FINE_HZ)
        steep = i + int(np.argmax(slope[i : i + round(TOP_S * FINE_HZ)]))
        lowest = wave[max(0, i - round(0.05 * FINE_HZ)) : steep + 1].min()
        feet.append(t[steep] - (wave[steep] - lowest) / slope[steep])
    return np.array(feet)


def _air(t: np.ndarray, starts, outs, stops, shallow) -> np.ndarray:
    """The temperature at the probe above the coolest air breathed in, degrees C. It follows the air that flows past, faster
    where more flows (as its square root) and faster when cooling than when warming; with no flow it cools slowly."""
    felt = np.zeros(len(t))
    now = 0.5 * SWING_C
    edges = [(a, b, c, d, depth) for a, b, c, d, depth in zip(starts, outs, stops, np.r_[starts[1:], np.inf], shallow)]
    for start, out, stop, end, depth in edges:
        for begin, finish, target, tau in ((start, out, SWING_C * depth, COOL_S), (out, stop, SWING_C, WARM_S),
                                           (stop, end, 0.0, STILL_S)):
            a, b = (int(np.searchsorted(t, x, "left")) for x in (begin, finish))
            if a == b:
                continue
            flow = np.ones(b - a) if tau == STILL_S else np.sqrt(np.sin(np.pi * np.clip((t[a:b] - begin) / (finish - begin),
                                                                                      0, 1)))
            felt[a:b] = target + (now - target) * np.exp(-np.cumsum(flow) / (tau * FINE_HZ))
            now = felt[b - 1]
    return felt


# ---- Noise and circuits ---------------------------------------------------------------------------------------------


def _slow(rng, n: int) -> np.ndarray:
    """A slow change, SD 1, new about every `SLOW_S`."""
    points = rng.normal(0.0, 1.0, int(n / FINE_HZ / SLOW_S) + 5)
    x = np.arange(n) / FINE_HZ / SLOW_S
    i, f = x.astype(int), x % 1
    f = (1 - np.cos(np.pi * f)) / 2
    return points[i] * (1 - f) + points[i + 1] * f


def _band(rng, n: int, low_hz: float, high_hz: float) -> np.ndarray:
    """Noise between two frequencies, RMS 1 over the whole of it."""
    spectrum = np.fft.rfft(rng.normal(0.0, 1.0, n))
    f = np.fft.rfftfreq(n, 1 / FINE_HZ)
    spectrum[(f < low_hz) | (f > high_hz)] = 0
    noise = np.fft.irfft(spectrum, n)
    return noise / noise.std()


def _ramped(t: np.ndarray, start: float, end: float, ramp: float = 0.1) -> np.ndarray:
    """1 from start to end, with a smooth way up and down inside."""
    x = np.clip(np.minimum((t - start) / ramp, (end - t) / ramp), 0, 1)
    return (1 - np.cos(np.pi * x)) / 2


def through(facts: SensorFacts, wave: np.ndarray, rate_hz: float) -> np.ndarray:
    """`wave` through the sensor's circuit and its delay, volts about the resting level. In the Laplace variable
    s = 2 pi j f, each zero z Hz is a root at -2 pi z and each pole likewise, scaled so that its factor is 1 at 0 Hz (a zero
    at 0 Hz: s / 2 pi). The wave is held at its ends, so that nothing rings there."""
    pad = round(8 * rate_hz)
    n = 2 ** math.ceil(math.log2(len(wave) + 2 * pad))
    x = np.concatenate([np.full(pad, wave[0]), wave, np.full(n - pad - len(wave), wave[-1])])
    ramp = np.linspace(0, 1, n - pad - len(wave))  # back to the first value, since the transform is round
    x[pad + len(wave) :] += (wave[0] - wave[-1]) * (1 - np.cos(np.pi * ramp)) / 2
    s = 2j * np.pi * np.fft.rfftfreq(n, 1 / rate_hz)
    response = np.full(len(s), facts.gain, complex)
    for z in facts.zeros_hz:
        root = -2 * np.pi * z
        response *= (s - root) / (2 * np.pi if z == 0 else -root)
    roots = [complex(-p, 0) for p in facts.poles_hz]
    for real, imaginary in facts.pole_pairs_hz:
        roots += [complex(real, imaginary), complex(real, -imaginary)]
    for root in roots:
        response *= -2 * np.pi * root / (s - 2 * np.pi * root)
    response *= np.exp(-s * facts.delay_ms / 1000)
    return np.fft.irfft(np.fft.rfft(x) * response, n)[pad : pad + len(wave)]


def time_code(t: np.ndarray) -> np.ndarray:
    """The box's line: each second one code of 200 ms, a high and a low of 10 ms, 32 bits of 5 ms, a low and a high of 10 ms,
    then low for 800 ms (wl-sync, `wl_sync/barcode.py` at 2024364). The number it holds here is the second's own."""
    second = np.floor(t).astype(np.int64)
    ms = (t - second) * 1000
    bit = np.clip(((ms - 20) // 5).astype(np.int64), 0, 31)
    high = np.where((ms >= 20) & (ms < 180), (second >> (31 - bit)) & 1, (ms < 10) | ((ms >= 190) & (ms < 200)))
    return np.where(high, CODE_V, 0.0)


# ---- The whole ------------------------------------------------------------------------------------------------------


def draw(script: Script, pulse: SensorFacts, breath: SensorFacts, daq: DaqFacts, seconds: float, seed: int) -> Body:
    """The channels' volts for `seconds` of `script`, and the truth. The same seed gives the same volts."""
    n = round(seconds * daq.rate_hz)
    if n < 1:
        raise ValueError(f"{seconds} s at {daq.rate_hz:g}/s is not one sample")
    rng = np.random.default_rng([seed, 5])
    loud = 0.0 if script.plain else 1.0
    fine = np.arange(-2 * FINE_HZ, round((seconds + 2) * FINE_HZ) + 1) / FINE_HZ
    m = len(fine)

    starts, outs, stops = _breaths(script, seconds, rng)
    shallow = loud * np.minimum(np.abs(rng.normal(0.0, DEPTH_CHANCE, len(starts))), 0.5)
    air = _air(fine, starts, outs, stops, shallow)
    onsets = _beats(script, seconds, starts, rng)
    middle = np.interp(fine, starts, np.arange(len(starts)))  # breaths since the first, in parts
    sway = np.sin(2 * np.pi * middle)
    heights = np.exp(loud * (HEIGHT_CHANCE * rng.normal(0, 1, len(onsets))
                             + np.interp(onsets, fine, HEIGHT_SLOW * _slow(rng, m) + HEIGHT_BREATH * sway)))
    light = _pulse_wave(fine, onsets, heights)
    inside = (onsets > fine[0] + 0.1) & (onsets < fine[-1] - 0.5)
    feet = _feet(fine, light, onsets[inside])

    # At the sensor
    clip_on = np.ones(m)
    fallen = np.zeros(m)
    for e in script.events:
        if e.kind == "clip_off":
            off = (fine >= e.start_s) & (fine < e.end_s)
            clip_on[off] = 0.0
            fallen[off] = e.size
    light = light * clip_on + fallen
    if loud:
        light += PULSE_DRIFT * _slow(rng, m) + PULSE_BREATH * sway * clip_on + PULSE_TREMOR * clip_on * _band(rng, m, *MOVE_HZ)
        air = air + BREATH_DRIFT * _slow(rng, m) + BREATH_TREMOR * _band(rng, m, *MOVE_HZ)
    moved = np.zeros(m)
    for e in script.events:
        if e.kind == "movement":
            moved += e.size * _ramped(fine, e.start_s, e.end_s)
        elif e.kind == "juice":
            since = np.maximum(fine - e.start_s, 0.0)
            wet = np.minimum(since / JUICE_HIT_S, 1.0) * np.exp(-since / JUICE_DRY_S)
            air = air * (1 - wet) - wet * JUICE_C * e.size
        elif e.kind == "lamp":
            on = _ramped(fine, e.start_s, e.end_s, 0.002)
            light += LAMP_PULSE * e.size * on * (1 + np.sin(2 * np.pi * LAMP_HZ * fine))
            air = air + LAMP_BREATH * e.size * _ramped(fine, e.start_s, e.end_s, 1.0)
    if moved.any():
        light += MOVE_PULSE * moved * clip_on * _band(rng, m, *MOVE_HZ)
        air = air + MOVE_BREATH * moved * _band(rng, m, *MOVE_HZ)

    # At the card
    t = np.arange(n) / daq.rate_hz

    def during(e):
        return (t >= e.start_s) & (t < e.end_s)

    volts = {"BARCODE_RAW": time_code(t)}
    for name, facts, wave, rest in (("PULSE", pulse, light, PULSE_REST_V), ("BREATH", breath, air, BREATH_REST_V)):
        if name in daq.channels:
            v = np.clip(rest + np.interp(t, fine, through(facts, wave, FINE_HZ)), facts.volts_low, facts.volts_high)
            for e in script.events:
                if e.kind == "sentinel":
                    on = during(e)
                    v[on] = SENTINEL_V + rng.normal(0.0, SENTINEL_NOISE_V, int(on.sum()))
            volts[name] = v + loud * HUM_V * np.sin(2 * np.pi * HUM_HZ * t + 1.0)
    if GROUND in daq.channels:
        volts[GROUND] = np.zeros(n)
    gaps = []
    for e in script.events:
        if e.kind == "box_off":
            for v in volts.values():
                v[during(e)] = 0.0
        elif e.kind == "lost":
            gaps.append((math.ceil(e.start_s * daq.rate_hz), min(n, math.ceil(e.end_s * daq.rate_hz))))
    step = (daq.volts[1] - daq.volts[0]) / CARD_STEPS
    for name, v in volts.items():
        v = np.clip(v + loud * rng.normal(0.0, NOISE_V, n), *daq.volts)
        volts[name] = (np.round(v / step) * step).astype(np.float32)
        for a, b in gaps:
            volts[name][a:b] = np.nan

    def told(x):
        return x[(x >= 0) & (x < seconds)]

    return Body(volts, told(feet), told(starts), told(outs), tuple(sorted(gaps)))
