"""The simulated acquisition card: what the sync box's copies of its channels would give during a simulated run
(the design's §3.4), and the card's file and data file (`docs/contracts/signals.md`).

`draw(script, daq, seconds, seed, sounds=())` gives every channel's samples, by name, for `SimRun.channels`
(`wl_xspectator/simrig.py` leaves them empty; `fill` puts them there):
- **noise** on every sound channel, `NOISE_V` RMS;
- the script's `shake` (ACC sways at `SHAKE_HZ`, `SHAKE_V` amplitude) and `mic_off` (that channel holds −5.0 V, the
  sentinel, with a little noise);
- `sounds`: `Tone`s (a sine on one channel) and `Burst`s (one channel held at a voltage), added to the noise;
- **clipping**: the sync box's outputs stop at ±`SYNC_BOX_V`, then the card's range clips again.

Sample j is taken at j / rate_hz s from the run's start, the start the script's times and the simulated rig's triggers
share. BARCODE_RAW is left at 0 V: the barcode is read by the cameras (simrig) and not drawn here. No pulse and no breath
is drawn here either: a card that lists PULSE or BREATH gets −5.0 V on it, "not measured", and 0 V on its GROUND.

**A simulation, not a recording.** Its levels, its sway and the sync box's range are this module's choices (ASSUMED),
made so that each event is plain; none is a card's or a microphone's measurement.
"""

from __future__ import annotations

import json
import math
import struct
import tomllib
from dataclasses import dataclass
from pathlib import Path

import numpy as np

CHANNELS = ("MIC", "MIC2", "ACC", "BARCODE_RAW")  # every card has these
BODY_CHANNELS = ("PULSE", "BREATH")  # a card has either, both or neither
GROUND = "GROUND"  # a grounded input, read before the pulse so that nothing leaks into it; used by nothing
SOUND_CHANNELS = ("MIC", "MIC2", "ACC")
SENTINEL_V = -5.0
NOISE_V = 0.001  # every sound channel's noise, RMS: -60 dB re 1 V
SENTINEL_NOISE_V = 0.0005  # a dead channel's wobble about -5.0 V, inside any tolerance the fixtures use
SHAKE_HZ, SHAKE_V = 12.0, 0.5  # the accelerometer while the animal shakes
SYNC_BOX_V = 5.0  # the sync box's outputs stop here, both ways (ASSUMED: its sentinel is the bottom of its range)

MAGIC = b"XSDQ"
VERSION = 2
_PREFIX = struct.Struct("<4sHHI")  # magic, version, reserved (0), header JSON length
_FACT_KEYS = ("name", "rate_hz", "volts", "channels")


class DaqError(ValueError):
    """A card's file or data file that cannot be used. The message starts with the file; `key` names the key."""

    def __init__(self, message: str, key: str = ""):
        super().__init__(message)
        self.key = key


@dataclass(frozen=True)
class DaqFacts:
    name: str
    rate_hz: float
    volts: tuple[float, float]
    channels: tuple[str, ...]  # the order of the card's inputs in a frame
    delay_ms: float | None = None  # absent until measured: sound is then placed by arrival alone

    @property
    def width(self) -> int:
        """The inputs in a frame, the grounded one included."""
        return len(self.channels)

    def offset_ns(self, channel: str) -> int:
        """How long after its frame's first input `channel` is read, by its place in the list, the inputs spread evenly
        over the frame (ASSUMED). No placed time holds it: every channel of a frame is placed at the frame's one time."""
        if channel not in self.channels:
            raise DaqError(f"{self.name}: channels: has no {channel}", "channels")
        return math.floor(self.channels.index(channel) * 1e9 / (self.rate_hz * self.width))


def _number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _facts(values: dict, where: str, extra: tuple[str, ...] = ()) -> DaqFacts:
    def fail(key, why):
        raise DaqError(f"{where}: {key}: {why}", key)

    for key in _FACT_KEYS + extra:
        if key not in values:
            fail(key, "is missing")
    unknown = sorted(set(values) - set(_FACT_KEYS) - set(extra) - {"delay_ms"})
    if unknown:
        fail(unknown[0], "is unknown")
    if not isinstance(values["name"], str) or not values["name"]:
        fail("name", "is not a name")
    if not _number(values["rate_hz"]) or values["rate_hz"] <= 0:
        fail("rate_hz", "is not a number above 0")
    volts = values["volts"]
    if not (isinstance(volts, list) and len(volts) == 2 and all(map(_number, volts)) and volts[0] < volts[1]):
        fail("volts", "is not [least, most] with least below most")
    channels = values["channels"]
    if not (isinstance(channels, list) and all(c in (*CHANNELS, *BODY_CHANNELS, GROUND) for c in channels)
            and len(set(channels)) == len(channels) and set(CHANNELS) <= set(channels)):
        fail("channels", f"is not {', '.join(CHANNELS)}, and {', '.join(BODY_CHANNELS)} and {GROUND} where the card has "
                         "them, each once, in the card's order")
    if GROUND in channels and channels[channels.index(GROUND) + 1 :][:1] != ["PULSE"]:
        fail("channels", "has GROUND, but not right before PULSE")
    if set(BODY_CHANNELS) & set(channels) and not volts[0] < SENTINEL_V:
        fail("volts", 'does not reach below -5.0 V, which on PULSE and BREATH says "not measured"')
    delay = values.get("delay_ms")
    if delay is not None and (not _number(delay) or delay < 0):
        fail("delay_ms", "is not a number, 0 or more")
    return DaqFacts(values["name"], float(values["rate_hz"]), (float(volts[0]), float(volts[1])), tuple(channels),
                    None if delay is None else float(delay))


def load_daq(path: str | Path) -> DaqFacts:
    """A card's file (`daq/<model>.toml`). Raises DaqError naming the file and the key."""
    path = Path(path)
    try:
        values = tomllib.loads(path.read_bytes().decode())
    except (OSError, UnicodeDecodeError):
        raise DaqError(f"{path}: cannot be read") from None
    except tomllib.TOMLDecodeError as e:
        raise DaqError(f"{path}: is not TOML: {e}") from None
    return _facts(values, str(path))


# ---- Drawing --------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Tone:
    """A sine of `volts` amplitude at `hz` on `channel` from `start_s` until `end_s`."""

    channel: str
    start_s: float
    end_s: float
    hz: float
    volts: float


@dataclass(frozen=True)
class Burst:
    """`channel` held at `volts` from `start_s` until `end_s`, on top of its noise: a loud sound, clipped by the sync
    box when it passes its range."""

    channel: str
    start_s: float
    end_s: float
    volts: float


def _check(sound) -> None:
    if not isinstance(sound, (Tone, Burst)):
        raise ValueError("a sound is a Tone or a Burst")
    if sound.channel not in SOUND_CHANNELS:
        raise ValueError(f"{type(sound).__name__}: channel is not one of {', '.join(SOUND_CHANNELS)}: {sound.channel}")
    if not (_number(sound.start_s) and _number(sound.end_s) and 0 <= sound.start_s < sound.end_s):
        raise ValueError(f"{type(sound).__name__}: its times are not 0 or more, ending after they start")


def draw(script, daq: DaqFacts | str | Path, seconds: float, seed: int, sounds=()) -> dict[str, np.ndarray]:
    """Every channel's samples for `seconds` of `script`, float32 volts, by name."""
    facts = daq if isinstance(daq, DaqFacts) else load_daq(daq)
    for sound in sounds:
        _check(sound)
    n = round(seconds * facts.rate_hz)
    if n < 1:
        raise ValueError(f"{seconds} s at {facts.rate_hz:g}/s is not one sample")
    t = np.arange(n) / facts.rate_hz
    rng = np.random.default_rng([seed, 7])
    channels = {name: rng.normal(0.0, NOISE_V, n) for name in SOUND_CHANNELS}
    channels["BARCODE_RAW"] = np.zeros(n)
    for name in facts.channels:
        if name not in channels:
            channels[name] = np.full(n, 0.0 if name == GROUND else SENTINEL_V)

    def during(start, end):
        return (t >= start) & (t < end)

    for event in script.events:
        if event.kind == "shake":
            on = during(event.start_s, event.end_s)
            channels["ACC"][on] += SHAKE_V * np.sin(2 * np.pi * SHAKE_HZ * (t[on] - event.start_s))
    for sound in sounds:
        on = during(sound.start_s, sound.end_s)
        if isinstance(sound, Tone):
            channels[sound.channel][on] += sound.volts * np.sin(2 * np.pi * sound.hz * (t[on] - sound.start_s))
        else:
            channels[sound.channel][on] += sound.volts
    for name in SOUND_CHANNELS:
        channels[name] = np.clip(channels[name], -SYNC_BOX_V, SYNC_BOX_V)
    for event in script.events:
        if event.kind == "mic_off":
            on = during(event.start_s, event.end_s)
            channels[event.channel][on] = SENTINEL_V + rng.normal(0.0, SENTINEL_NOISE_V, int(on.sum()))
    low, high = facts.volts
    return {name: np.clip(channels[name], low, high).astype(np.float32) for name in channels}


def fill(run, daq: DaqFacts | str | Path, seed: int, sounds=()) -> dict[str, np.ndarray]:
    """Draws the run's channels from its own script and length, puts them in `run.channels`, and returns them."""
    run.channels = draw(run.script, daq, run.seconds, seed, sounds)
    return run.channels


# ---- The card's data file -------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class DaqData:
    facts: DaqFacts
    block_frames: int
    start_ns: int  # the time of sample 0
    lag_ns: int  # from a block's last sample to its arrival
    samples: np.ndarray  # (frames, facts.width) float32, laid out by facts.channels

    def blocks(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Each block's first frame, frames and arrival, as the contract places them."""
        n = len(self.samples)
        first = np.arange(0, n, self.block_frames, dtype=np.int64)
        frames = np.minimum(self.block_frames, n - first)
        last = first + frames - 1
        arrived = self.start_ns + self.lag_ns + np.floor(last * 1e9 / self.facts.rate_hz).astype(np.int64)
        return first, frames, arrived

    def placed(self, delay_ms: float | None = None) -> np.ndarray:
        """Each sample's placed time, with the card's stated delay (the facts' unless given)."""
        from wl_xspectator.signalsref import ns_of_ms, placed_ns

        delay = self.facts.delay_ms if delay_ms is None else delay_ms
        _, frames, arrived = self.blocks()
        return placed_ns(arrived, frames, self.facts.rate_hz, 0 if delay is None else ns_of_ms(delay))


def interleave(facts: DaqFacts, channels: dict[str, np.ndarray]) -> np.ndarray:
    """(frames, facts.width) float32, each frame in the card's order."""
    return np.stack([np.asarray(channels[name], np.float32) for name in facts.channels], axis=1)


def encode(data: DaqData) -> bytes:
    facts = data.facts
    if not (isinstance(data.block_frames, int) and data.block_frames >= 1):
        raise DaqError("block_frames: is not a whole number above 0", "block_frames")
    samples = np.asarray(data.samples, "<f4")
    if samples.ndim != 2 or samples.shape[1] != facts.width:
        raise DaqError(f"samples: are not (frames, {facts.width})", "samples")
    header = {"name": facts.name, "rate_hz": facts.rate_hz, "volts": list(facts.volts), "channels": list(facts.channels)}
    if facts.delay_ms is not None:
        header["delay_ms"] = facts.delay_ms
    header.update(block_frames=data.block_frames, start_ns=int(data.start_ns), lag_ns=int(data.lag_ns))
    text = json.dumps(header, separators=(",", ":")).encode()
    return _PREFIX.pack(MAGIC, VERSION, 0, len(text)) + text + samples.tobytes()


def write(path: str | Path, data: DaqData) -> None:
    Path(path).write_bytes(encode(data))


def decode(data: bytes, where: str = "data") -> DaqData:
    def fail(key, why):
        raise DaqError(f"{where}: {key}: {why}", key)

    if len(data) < _PREFIX.size:
        fail("magic", "is missing: the file is too short")
    magic, version, reserved, length = _PREFIX.unpack_from(data)
    if magic != MAGIC:
        fail("magic", "is not XSDQ")
    if version != VERSION:
        fail("version", f"is {version}, not {VERSION}")
    if reserved:
        fail("reserved", "is not 0")
    try:
        header = json.loads(data[_PREFIX.size : _PREFIX.size + length])
    except ValueError:
        fail("header", "is not JSON")
    if not isinstance(header, dict):
        fail("header", "is not a JSON object")
    facts = _facts(header, where, ("block_frames", "start_ns", "lag_ns"))
    for key in ("block_frames", "start_ns", "lag_ns"):
        if type(header[key]) is not int or (key != "start_ns" and header[key] < (1 if key == "block_frames" else 0)):
            fail(key, "is not a whole number in range")
    body = data[_PREFIX.size + length :]
    if len(body) % (4 * facts.width):
        fail("samples", f"are {len(body)} bytes: not a whole number of frames of {facts.width} f32")
    samples = np.frombuffer(body, "<f4").reshape(-1, facts.width).copy()
    return DaqData(facts, header["block_frames"], header["start_ns"], header["lag_ns"], samples)


def read(path: str | Path) -> DaqData:
    return decode(Path(path).read_bytes(), str(path))
