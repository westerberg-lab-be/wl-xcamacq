"""The simulated head: a rigid head that moves as its script says, seen by the rig's face cameras.

`draw(script, rig, calibration, head, seconds, seed)` gives a `HeadRun`: for every set, the head's true place and angles,
and where each point of its shape is seen in each face camera, by `Calibration`'s own projection. `HeadRun.spots` gives
what the cameras saw with noise, as `headshape.from_video` takes it; `HeadRun.truth` the truth file
(`docs/contracts/truth.md`).

**A simulation, not an animal.** A point is hidden when the head's surface there faces away from the camera, when it lies
outside the picture, or when the script hides it. Which way the surface faces at each point is the simulation's own
(`tests/fixtures/head/outward.json`) and no part of a head shape. One part of the head hiding another (the nose an eye) is
not simulated. The body cameras see nothing.

Set s is trigger s, taken at s / rate_hz s; the script's times are in those seconds.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from wl_xspectator import truth
from wl_xspectator.calibration import Calibration, check_rig
from wl_xspectator.headshape import Shape, Spot, rotation
from wl_xspectator.message import SLOTS
from wl_xspectator.rig import Rig, load_rig

#: What each kind changes, of (x, y, z, turn, nod, tilt), by its amount: degrees, or mm for `sink`.
MOVES = {"turn": (3, 1.0), "nod": (4, 1.0), "lean": (5, 1.0), "sink": (1, -1.0)}
KINDS = (*MOVES, "leave", "hide")
LEAVE_MM = 600.0  # down, out of every face picture: a simulation's choice


@dataclass(frozen=True)
class Event:
    """One thing the head does from `start_s` until `end_s`. With no event it stays, at the rig's origin, all angles 0.

    - `turn` (`amount` in degrees, positive to its left), `nod` (positive up), `lean` (its tilt, positive toward its right
      shoulder) and `sink` (mm down): it gets there smoothly in `over_s`, holds, and is back at `end_s`. Events add up.
    - `leave`: it sinks out of every picture in the same way, and comes back.
    - `hide` (`names`, or every point if left out; `slot`, or every camera): these points are not seen.
    """

    kind: str
    start_s: float
    end_s: float
    amount: float | None = None
    over_s: float = 0.5  # at most half of the event
    names: tuple[str, ...] | None = None
    slot: int | None = None

    def __post_init__(self):
        if self.kind not in KINDS:
            raise ValueError(f"kind {self.kind}: not one of {', '.join(KINDS)}")
        if not all(math.isfinite(v) for v in (self.start_s, self.end_s)) or not 0 <= self.start_s < self.end_s:
            raise ValueError(f"{self.kind}: its times are not 0 or more, the end after the start")
        if (self.kind in MOVES) != (self.amount is not None):
            raise ValueError(f"{self.kind} {'needs an' if self.kind in MOVES else 'takes no'} amount")
        if self.amount is not None and not math.isfinite(self.amount):
            raise ValueError(f"{self.kind}: amount is not a finite number")
        if not (math.isfinite(self.over_s) and self.over_s > 0):
            raise ValueError(f"{self.kind}: over_s is not above 0")
        if self.kind != "hide" and (self.names is not None or self.slot is not None):
            raise ValueError(f"{self.kind} takes no names and no slot")
        if self.slot is not None and self.slot not in range(SLOTS):
            raise ValueError(f"hide: slot is not 0 to {SLOTS - 1}: {self.slot}")

    def share(self, times: np.ndarray) -> np.ndarray:
        """How far into the move it is at each time, 0 to 1."""
        over = min(self.over_s, (self.end_s - self.start_s) / 2)
        in_and_out = np.minimum(times - self.start_s, self.end_s - times) / over
        return (1 - np.cos(np.pi * np.clip(in_and_out, 0, 1))) / 2


@dataclass(frozen=True)
class SimHead:
    """A head shape, and for each of its points the direction its surface faces, in the head's frame: the simulation's."""

    shape: Shape
    outward: np.ndarray  # (points, 3), of length 1

    @classmethod
    def load(cls, shape: str | Path, outward: str | Path) -> SimHead:
        found, faces = Shape.load(shape), json.loads(Path(outward).read_text())["outward"]
        if set(faces) != set(found.names):
            raise ValueError(f"{outward}: does not name the points of {shape}, each once")
        directions = np.array([faces[name] for name in found.names], float)
        return cls(found, directions / np.linalg.norm(directions, axis=1, keepdims=True))


@dataclass
class HeadRun:
    """One drawn run, (sets, keypoints) with the keypoints slot after slot: `x`, `y` (full-sensor px, float64) and
    `visible`. `head`: (sets, 6), x, y, z in mm and turn, nod, tilt in degrees."""

    rate_hz: float
    seed: int
    roles: tuple[str, ...]
    names: tuple[tuple[str, ...], ...]
    x: np.ndarray
    y: np.ndarray
    visible: np.ndarray
    head: np.ndarray

    @property
    def sets(self) -> int:
        return len(self.head)

    def truth(self) -> truth.Truth:
        return truth.Truth(0, tuple(zip(self.roles, self.names)), self.x.astype(np.float32), self.y.astype(np.float32),
                           self.visible, self.head.astype(np.float32))

    def spots(self, noise_px: float) -> list[list[Spot]]:
        """Every visible point of every set, with Gaussian noise of `noise_px` (above 0), its stated error, from the seed."""
        noise = np.random.default_rng(self.seed).normal(0, noise_px, (2, *self.x.shape))
        x, y = self.x + noise[0], self.y + noise[1]
        columns = [(slot, name) for slot, names in enumerate(self.names) for name in names]
        return [[Spot(*columns[i], float(x[s, i]), float(y[s, i]), noise_px) for i in np.flatnonzero(self.visible[s])]
                for s in range(self.sets)]


def draw(script, rig: Rig | str | Path, calibration: Calibration, head: SimHead, seconds: float, seed: int) -> HeadRun:
    """The run of `script`, a list of `Event`s. The seed draws the noise of `HeadRun.spots`; where the head is follows
    the script alone."""
    rig = rig if isinstance(rig, Rig) else load_rig(rig)
    check_rig(calibration, rig)
    names = head.shape.names
    for event in script:
        for name in event.names or ():
            if name not in names:
                raise ValueError(f"hide: {name} is not a point of the head")
    faces = [k for k, slot in enumerate(rig.slots) if slot.role.startswith("face")]
    rate, = {rig.slots[k].camera.rate_hz for k in faces}
    count = round(seconds * rate)
    if count < 1:
        raise ValueError(f"{seconds} s at {rate:g}/s is not one set")

    times = np.arange(count) / rate
    true = np.zeros((count, 6))
    hidden = np.zeros((count, SLOTS, len(names)), bool)
    for event in script:
        if event.kind in MOVES:
            column, sign = MOVES[event.kind]
            true[:, column] += sign * event.amount * event.share(times)
        elif event.kind == "leave":
            true[:, 1] -= LEAVE_MM * event.share(times)
        else:
            on = (times >= event.start_s) & (times < event.end_s)
            which = np.array([event.names is None or name in event.names for name in names])
            for slot in range(SLOTS) if event.slot is None else (event.slot,):
                hidden[:, slot] |= on[:, None] & which

    turns = np.array([rotation(*angles) for angles in true[:, 3:]])
    places = np.einsum("sij,pj->spi", turns, head.shape.places()) + true[:, None, :3]
    outward = np.einsum("sij,pj->spi", turns, head.outward)
    pixels, seen = [], []
    for k in faces:
        camera = calibration.cameras[k]
        at = camera.sees_all(places.reshape(-1, 3))[0].reshape(count, len(names), 2)
        toward = ((camera.center() - places) * outward).sum(axis=2) > 0
        size = np.array([camera.width_px, camera.height_px])
        with np.errstate(invalid="ignore"):
            inside = ((at >= -0.5) & (at < size - 0.5)).all(axis=2)  # a pixel's center is at an integer
        seen.append(toward & inside & ~hidden[:, k])
        pixels.append(np.where(np.isfinite(at), at, (size - 1) / 2))  # behind the camera: hidden
    x, y = np.moveaxis(np.concatenate(pixels, axis=1), 2, 0)
    return HeadRun(rate, seed, tuple(s.role for s in rig.slots),
                   tuple(names if k in faces else () for k in range(SLOTS)), x, y, np.concatenate(seen, axis=1), true)
