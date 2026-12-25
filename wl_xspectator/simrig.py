"""The simulated rig: the rig's cameras on one trigger line, watching a puppet that does what its script says.

`draw(script, rig, seconds, seed)` gives a `SimRun`: for every set, where each keypoint of each camera really was
(x, y, visible), which of the script's events were on, and which cameras took a frame; each camera's image of any set,
drawn when asked; the barcode line's state at every trigger; and the acquisition card's channels, which
`simsound.draw` fills (the plan's Task 7). `SimRun.write` puts the cameras' frames as `XSFR` files
(`docs/contracts/frame-record.md`) and the truth file (`docs/contracts/truth.md`) in a folder.

**A simulation, not an animal.** The puppet is a textured background with each keypoint a disc of its own gray. Its
layout, its moves and its grays are this module's choices, made so that each event is plain to see; they are not a
monkey's measurements, and the keypoint names are fixtures (the lab's are settled with wl-xgameover's training). Every
camera number (size, rate, exposure, barcode line) comes from the rig's camera files: positions are shares of the
image, so the small test camera and the example camera give the same run but for sizes.

Times and sets: trigger t is taken at t / rate_hz s from the run's start, and the script's times are in those seconds.
Set 0 is the first trigger at which any camera took a frame (the program's first frame, the plan's Call 8), so
`first_trigger` is where the truth starts. Everything per set is indexed by set; the barcode, by trigger.

A camera with `every` above 1 is triggered on each `every`-th set, set 0 included, and takes no frame between. One the
stereoscope blocks still takes its frames, drawn as if nothing stood before it: only its status says "blocked".
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from wl_xspectator import frames, truth
from wl_xspectator.message import SLOTS, Status
from wl_xspectator.rig import Rig, load_rig

KINDS = ("raise_hand", "mouth_open", "tongue", "move", "camera_off", "lamp_dim", "mic_off", "shake", "blink")
SIDES = ("left", "right")
CHANNELS = ("MIC", "MIC2")  # the acquisition card's microphone channels (the design's §3.4)
LAMP_DIM_FACTOR = 0.25  # a dim lamp's share of the light, unless the event says: a simulation's choice

#: The keypoints, in table order: fixtures, not the lab's (the message's golden FACE and BODY, with the upper lids).
FACE = ("eye_l", "eye_r", "lid_l", "lid_r", "nose", "mouth_top", "mouth_low", "mouth_l", "mouth_r", "tongue", "chin",
        "ear_l", "ear_r", "head_top")
BODY = ("hand_l", "hand_r", "wrist_l", "wrist_r", "elbow_l", "elbow_r", "shoulder_l", "shoulder_r", "hip_l", "hip_r",
        "foot_l", "foot_r")

#: Where each keypoint rests, as (share of the width, share of the height), y down.
_FACE_REST = {"eye_l": (0.38, 0.38), "eye_r": (0.62, 0.38), "lid_l": (0.38, 0.31), "lid_r": (0.62, 0.31),
              "nose": (0.50, 0.52), "mouth_top": (0.50, 0.64), "mouth_low": (0.50, 0.70), "mouth_l": (0.42, 0.67),
              "mouth_r": (0.58, 0.67), "tongue": (0.50, 0.76), "chin": (0.50, 0.85), "ear_l": (0.22, 0.30),
              "ear_r": (0.78, 0.30), "head_top": (0.50, 0.12)}
_BODY_REST = {"hand_l": (0.30, 0.62), "hand_r": (0.70, 0.62), "wrist_l": (0.31, 0.56), "wrist_r": (0.69, 0.56),
              "elbow_l": (0.28, 0.45), "elbow_r": (0.72, 0.45), "shoulder_l": (0.36, 0.30),
              "shoulder_r": (0.64, 0.30), "hip_l": (0.40, 0.72), "hip_r": (0.60, 0.72), "foot_l": (0.38, 0.92),
              "foot_r": (0.62, 0.92)}
#: A raised hand: the hand, wrist and elbow of that side, above the shoulder.
_RAISED = {"left": {"hand_l": (0.28, 0.12), "wrist_l": (0.29, 0.18), "elbow_l": (0.30, 0.34)},
           "right": {"hand_r": (0.72, 0.12), "wrist_r": (0.71, 0.18), "elbow_r": (0.70, 0.34)}}
_OPEN_DROP = 0.10  # an open mouth drops the lower lip and the chin by this share of the height
_SIDE_SHIFT = 0.03  # the left camera sees the scene this share of the width to the right, the right one to the left;
#: the front one sees it straight
_SWAY = (0.05, 1.0)  # moving: the body sways sideways by this share of the width, at this many Hz

DISC_SHARE = 0.015  # a disc's radius, as a share of the image's smaller side
DISC_MIN_PX = 2.0  # but never under this, so a small test camera still shows every disc
DISC_FLOOR = 150  # the darkest disc; the background stays below `BACKGROUND[1]`
BACKGROUND = (20, 110)
NOISE_LEVELS = 3  # each frame adds 0 to this to every pixel


def disc_level(index: int, count: int) -> int:
    """The gray of keypoint `index` of a camera's `count`: from `DISC_FLOOR` to 250, each its own."""
    return DISC_FLOOR + (100 * index) // max(count - 1, 1)


def barcode_bit(seed: int, trigger: int) -> int:
    """The barcode line's state at `trigger`: the lowest bit of splitmix64's `trigger`-th number from `seed`, as
    `docs/contracts/frame-record.md` writes it. A simulation, not the lab's code."""
    mask = 2**64 - 1
    z = (seed + (trigger + 1) * 0x9E3779B97F4A7C15) & mask
    z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & mask
    z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & mask
    return (z ^ (z >> 31)) & 1


@dataclass(frozen=True)
class Event:
    """One thing the puppet or the rig does from `start_s` until `end_s`.

    - `raise_hand` (`side` "left" or "right"): that hand, wrist and elbow above the shoulder, in the body cameras.
    - `mouth_open`: the lower lip and the chin drop, in the face cameras.
    - `tongue`: the tongue is seen below the lower lip; hidden otherwise.
    - `move`: the body sways sideways; the face does not (the head is held).
    - `camera_off` (`slot`): that camera takes no frame.
    - `lamp_dim` (`slot`, or every camera if left out; `factor`, 0.25 if left out): its images that much as bright.
    - `mic_off` (`channel` "MIC" or "MIC2") and `shake`: the sound's and the accelerometer's (`simsound.draw`); no image
      changes.
    - `blink`: the upper lids come down onto the eyes, and the eyes are hidden.
    """

    kind: str
    start_s: float
    end_s: float
    side: str | None = None
    slot: int | None = None
    channel: str | None = None
    factor: float | None = None

    def __post_init__(self):
        if self.kind not in KINDS:
            raise ValueError(f"kind {self.kind}: not one of {', '.join(KINDS)}")
        if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in (self.start_s, self.end_s)):
            raise ValueError(f"{self.kind}: its times are not a finite number of seconds")
        if self.start_s < 0:
            raise ValueError(f"{self.kind}: starts before 0")
        if self.end_s <= self.start_s:
            raise ValueError(f"{self.kind}: ends at or before it starts")
        takes = {"raise_hand": {"side"}, "camera_off": {"slot"}, "lamp_dim": {"slot", "factor"},
                 "mic_off": {"channel"}}.get(self.kind, set())
        for name in ("side", "slot", "channel", "factor"):
            if getattr(self, name) is not None and name not in takes:
                raise ValueError(f"{self.kind} takes no {name}")
        if self.kind == "raise_hand" and self.side not in SIDES:
            raise ValueError(f"raise_hand: side is not left or right: {self.side}")
        if self.kind == "camera_off" and self.slot not in range(SLOTS):
            raise ValueError(f"camera_off: slot is not 0 to {SLOTS - 1}: {self.slot}")
        if self.kind == "lamp_dim" and self.slot is not None and self.slot not in range(SLOTS):
            raise ValueError(f"lamp_dim: slot is not 0 to {SLOTS - 1}: {self.slot}")
        if self.kind == "lamp_dim" and self.factor is not None and not 0 < self.factor <= 1:
            raise ValueError(f"lamp_dim: factor is not above 0 and at most 1: {self.factor}")
        if self.kind == "mic_off" and self.channel not in CHANNELS:
            raise ValueError(f"mic_off: channel is not MIC or MIC2: {self.channel}")


@dataclass(frozen=True)
class Script:
    """What happens in a run: events, each with its times. Events may overlap."""

    events: tuple[Event, ...] = ()

    def __post_init__(self):
        object.__setattr__(self, "events", tuple(self.events))
        if not all(isinstance(e, Event) for e in self.events):
            raise ValueError("a script holds Events")


@dataclass
class SimRun:
    """One drawn run. Per set: `x`, `y` (full-sensor pixels, float32) and `visible` (bool), (sets, keypoints) with the
    keypoints slot after slot in table order; `present` (uint8, bit k for slot k: that camera took a frame, a blocked one
    included); `status` (uint8, (sets, slots)): `Status` as grouping would say it, no lamp or model judged; `states`
    (name -> bool per set).
    Per trigger: `barcode` (uint8). `channels`: the acquisition card's channels by name, which `simsound.draw` fills
    (the plan's Task 7); empty until then."""

    script: Script
    rig: Rig
    seconds: float
    seed: int
    rate_hz: float
    triggers: int
    first_trigger: int
    roles: tuple[str, ...]
    names: tuple[tuple[str, ...], ...]
    x: np.ndarray
    y: np.ndarray
    visible: np.ndarray
    present: np.ndarray
    status: np.ndarray
    states: dict[str, np.ndarray]
    barcode: np.ndarray
    lamp: np.ndarray  # (sets, slots): each camera's share of its light
    channels: dict[str, np.ndarray] = field(default_factory=dict)
    _textures: dict[int, np.ndarray] = field(default_factory=dict, repr=False)

    @property
    def sets(self) -> int:
        return self.x.shape[0]

    def _columns(self, slot: int) -> slice:
        start = sum(len(n) for n in self.names[:slot])
        return slice(start, start + len(self.names[slot]))

    def _texture(self, slot: int) -> np.ndarray:
        """The slot's background, the same in every frame: soft stripes and grain, from the seed."""
        if slot not in self._textures:
            camera = self.rig.slots[slot].camera
            h, w = camera.height_px, camera.width_px
            rng = np.random.default_rng([self.seed, slot, 1])
            u = (np.arange(w) + 0.5) / w
            v = (np.arange(h) + 0.5) / h
            fu, fv, pu, pv = rng.uniform(2, 6), rng.uniform(2, 6), rng.uniform(0, 2 * np.pi), rng.uniform(0, 2 * np.pi)
            stripes = np.sin(2 * np.pi * fv * v + pv)[:, None] * np.cos(2 * np.pi * fu * u + pu)[None, :]
            low, high = BACKGROUND
            grain = rng.uniform(-1, 1, (h, w))
            self._textures[slot] = np.clip((low + high) / 2 + 25 * stripes + 15 * grain, low, high - NOISE_LEVELS)
        return self._textures[slot]

    def image(self, slot: int, s: int) -> np.ndarray | None:
        """Camera `slot`'s image of set `s`, height x width uint8; nothing if the camera took no frame then."""
        if not self.present[s] >> slot & 1:
            return None
        camera = self.rig.slots[slot].camera
        h, w = camera.height_px, camera.width_px
        image = self._texture(slot).copy()
        radius = max(DISC_MIN_PX, DISC_SHARE * min(w, h))
        columns = self._columns(slot)
        names = self.names[slot]
        for i, (x, y, seen) in enumerate(zip(self.x[s, columns], self.y[s, columns], self.visible[s, columns])):
            if not seen:
                continue
            x0, x1 = max(int(math.floor(x - radius)), 0), min(int(math.ceil(x + radius)) + 1, w)
            y0, y1 = max(int(math.floor(y - radius)), 0), min(int(math.ceil(y + radius)) + 1, h)
            if x0 >= x1 or y0 >= y1:
                continue
            yy, xx = np.mgrid[y0:y1, x0:x1]
            inside = (xx - float(x)) ** 2 + (yy - float(y)) ** 2 <= radius**2
            image[y0:y1, x0:x1][inside] = disc_level(i, len(names))
        trigger = self.first_trigger + s
        image += np.random.default_rng([self.seed, slot, 2, trigger]).integers(0, NOISE_LEVELS + 1, (h, w))
        return np.clip(np.floor(image * self.lamp[s, slot] + 0.5), 0, 255).astype(np.uint8)

    def record(self, slot: int, s: int) -> frames.Record | None:
        """Camera `slot`'s `XSFR` record of set `s`, as a camera that counts every trigger it is given would make it:
        its frame number and trigger count are its own triggers' (one in `every`), `pulse` is the rig's trigger, its clock
        starts at 0 with the rig's trigger 0, and it reads the barcode on its camera file's line. Nothing if it took no
        frame."""
        image = self.image(slot, s)
        if image is None:
            return None
        camera = self.rig.slots[slot].camera
        trigger = self.first_trigger + s
        own = trigger // self.rig.slots[slot].every  # its triggers before this one
        bit = int(self.barcode[trigger])
        line = 1 << camera.barcode_line
        return frames.Record(slot=slot, barcode=frames.Barcode(bit), frame=own, pulse=trigger,
                             camera_ns=round(trigger * 1e9 / self.rate_hz),
                             exposure_ns=round(camera.exposure_ms * 1e6), width=camera.width_px,
                             height=camera.height_px, arrived_ns=0, pixels=image.tobytes(), lines=line * bit,
                             lines_read=line, triggers=own)

    def records(self, slot: int) -> Iterator[frames.Record]:
        """Every record camera `slot` took, in order."""
        for s in range(self.sets):
            record = self.record(slot, s)
            if record is not None:
                yield record

    def truth(self) -> truth.Truth:
        return truth.Truth(self.first_trigger, tuple(zip(self.roles, self.names)), self.x, self.y, self.visible)

    def write(self, folder: str | Path) -> list[Path]:
        """`slot<k>.xsfr` for each camera and `truth.bin`, in `folder`. Returns their paths."""
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        paths = []
        for slot in range(SLOTS):
            paths.append(folder / f"slot{slot}.xsfr")
            frames.write(paths[-1], slot, self.records(slot))
        paths.append(folder / "truth.bin")
        truth.write(paths[-1], self.truth())
        return paths


def _active(events: Sequence[Event], times: np.ndarray) -> np.ndarray:
    on = np.zeros(times.shape, bool)
    for event in events:
        on |= (times >= event.start_s) & (times < event.end_s)
    return on


def _states(script: Script, times: np.ndarray) -> dict[str, np.ndarray]:
    """Each event's state at each time, by name: every name, whether the script uses it or not."""
    def of(kind, **where):
        return _active([e for e in script.events if e.kind == kind and all(
            getattr(e, k) in v for k, v in where.items())], times)

    states = {f"raise_hand_{side}": of("raise_hand", side=(side,)) for side in SIDES}
    states.update({kind: of(kind) for kind in ("mouth_open", "tongue", "move", "shake", "blink")})
    states.update({f"camera_off_{s}": of("camera_off", slot=(s,)) for s in range(SLOTS)})
    states.update({f"lamp_dim_{s}": of("lamp_dim", slot=(s, None)) for s in range(SLOTS)})
    states.update({f"mic_off_{c}": of("mic_off", channel=(c,)) for c in CHANNELS})
    return states


def _sway(script: Script, times: np.ndarray) -> np.ndarray:
    """The body's sideways shift at each time, as a share of the width: a sine from each `move`'s start."""
    shift = np.zeros(times.shape)
    for event in script.events:
        if event.kind == "move":
            on = (times >= event.start_s) & (times < event.end_s)
            shift[on] += _SWAY[0] * np.sin(2 * np.pi * _SWAY[1] * (times[on] - event.start_s))
    return shift


def _puppet(role: str, states: dict[str, np.ndarray], sway: np.ndarray):
    """(u, v, visible) for one camera, each (times, keypoints): shares of the image, y down."""
    face = role.startswith("face")
    names = FACE if face else BODY
    rest = _FACE_REST if face else _BODY_REST
    n = sway.shape[0]
    u = np.tile([rest[k][0] for k in names], (n, 1))
    v = np.tile([rest[k][1] for k in names], (n, 1))
    visible = np.ones((n, len(names)), bool)
    col = {name: i for i, name in enumerate(names)}
    if face:
        drop = states["mouth_open"]
        for name in ("mouth_low", "chin"):
            v[drop, col[name]] += _OPEN_DROP
        visible[:, col["tongue"]] = states["tongue"]
        shut = states["blink"]
        for eye, lid in (("eye_l", "lid_l"), ("eye_r", "lid_r")):
            v[shut, col[lid]] = v[shut, col[eye]]
            visible[:, col[eye]] = ~shut
    else:
        for side, raised in _RAISED.items():
            up = states[f"raise_hand_{side}"]
            for name, (ru, rv) in raised.items():
                u[up, col[name]], v[up, col[name]] = ru, rv
        u += sway[:, None]
    u += _SIDE_SHIFT if role.endswith("left") else -_SIDE_SHIFT if role.endswith("right") else 0.0
    return names, u, v, visible


def draw(script: Script, rig: Rig | str | Path, seconds: float, seed: int) -> SimRun:
    """The run of `script` on `rig` for `seconds`, from `seed`: the seed draws the backgrounds, each frame's noise and the
    barcode; where the puppet is follows the script alone."""
    rig = rig if isinstance(rig, Rig) else load_rig(rig)
    cameras = [s.camera for s in rig.slots]
    if len({c.rate_hz for c in cameras}) != 1:
        raise ValueError("the rig's cameras run at different rates: one trigger line takes them all at one rate")
    if any((c.bits, c.pixel_format) != (8, "mono8") for c in cameras):
        raise ValueError("the simulated rig draws 8-bit mono8 images: a camera file says otherwise")
    if type(seed) is not int or not 0 <= seed < 2**64:
        raise ValueError(f"seed {seed}: a whole number from 0 to 2^64 - 1")
    rate = cameras[0].rate_hz
    triggers = round(seconds * rate)
    if triggers < 1:
        raise ValueError(f"{seconds} s at {rate:g}/s is not one trigger")

    times = np.arange(triggers) / rate
    every = _states(script, times)
    took = np.stack([~every[f"camera_off_{s}"] for s in range(SLOTS)], axis=1)
    if not took.any():
        raise ValueError("no camera takes a frame in the whole run")
    first = int(np.flatnonzero(took.any(axis=1))[0])
    times, took = times[first:], took[first:]
    states = {name: state[first:] for name, state in every.items()}
    sway = _sway(script, times)

    names, xs, ys, seen = [], [], [], []
    for slot, camera in zip(rig.slots, cameras):
        keypoints, u, v, visible = _puppet(slot.role, states, sway)
        names.append(keypoints)
        xs.append(u * camera.width_px - 0.5)  # a pixel's center at an integer
        ys.append(v * camera.height_px - 0.5)
        seen.append(visible)
    lamp = np.ones((len(times), SLOTS))
    for event in script.events:
        if event.kind == "lamp_dim":
            on = (times >= event.start_s) & (times < event.end_s)
            for slot in range(SLOTS) if event.slot is None else (event.slot,):
                lamp[on, slot] *= LAMP_DIM_FACTOR if event.factor is None else event.factor
    status = np.array([[rig.status_due(k, s) for k in range(SLOTS)] for s in range(len(times))], np.uint8)
    took &= np.arange(len(times))[:, None] % [s.every for s in rig.slots] == 0
    status[(status == Status.MEASURED) & ~took] = Status.NO_FRAME
    present = (took * (1 << np.arange(SLOTS))).sum(axis=1).astype(np.uint8)
    barcode = np.array([barcode_bit(seed, t) for t in range(triggers)], np.uint8)
    return SimRun(script=script, rig=rig, seconds=seconds, seed=seed, rate_hz=rate, triggers=triggers,
                  first_trigger=first, roles=tuple(s.role for s in rig.slots), names=tuple(names),
                  x=np.concatenate(xs, axis=1).astype(np.float32), y=np.concatenate(ys, axis=1).astype(np.float32),
                  visible=np.concatenate(seen, axis=1), present=present, status=status, states=states, barcode=barcode, lamp=lamp)
