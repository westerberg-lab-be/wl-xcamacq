#!/usr/bin/env python3
"""Holds the head's stated errors against the truth, in SIMULATION, and writes the tables of the record beside
docs/measurements/simulation/.

    nice .venv/bin/python tools/measure_head.py --out <tables.md>    # as in the record; --rigs and --heads change it

Each simulated rig goes the whole way, and no step of it is given the truth: a person holds a printed board before five cameras
(drawn pictures) and `calibrate.make` makes the calibration; the head moves for 3 s, a person marks its zero, and
`from_video` learns its shape with that calibration (section 11: a person marks a scan instead, and `from_marks` makes it); then C++'s `HeadFit`, through `xspectator_replay`, finds heads all over the
space from points with noise. Needs the C++ build and the extra `calibrate`.

What the numbers are, for each of a head's six:
- **chance**: the head found less the head that the same calibration and shape give from the same points without noise. The
  noise the message states (`mm_noise`, `deg_noise`) is of this part.
- **fixed**: that head without noise less the true one. It comes from the calibration, the shape's points and its zero, and stays.
- **total**: the head found less the true one: what a user of the message meets, and what the total error it states
  (`mm_error`, `deg_error`) is of.

The rig, the head, the boards and the drawing are the tests' (`tests/`): all invented, every number ASSUMED. It gives no time.
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime
import math
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT / "tools")]

import head_replay as hr  # noqa: E402
import signals_replay as rp  # noqa: E402
import test_calibrate as boards  # noqa: E402
import test_calibration as tc  # noqa: E402
import test_head_shape as films  # noqa: E402
from wl_xspectator import calibrate, headshape, signalsref  # noqa: E402
from wl_xspectator.message import Status  # noqa: E402

NUMBERS = ("x", "y", "z", "turn", "nod", "tilt")
NAMES = hr.HEAD.shape.names
LEFT, RIGHT, FRONT = hr.FACES
CAMERAS = {(LEFT,): "left", (RIGHT,): "right", (FRONT,): "front", (LEFT, RIGHT): "left, right", (LEFT, FRONT): "left, front",
           (RIGHT, FRONT): "right, front", hr.FACES: "all three"}
DESIGN_PX = 7.0  # about 1 mm at the head (0.8 mm for a side camera, 1.2 mm for the front one): the design's table assumed 1 mm
RATE = 100.0  # sets a second, as `head_replay.cpp`


# ---- One rig, from the boards to a head shape ------------------------------------------------------------------------


@dataclass
class Rig:
    """A calibration made from drawn boards and a shape, and what each says of its errors."""

    folder: Path
    calibration: object
    shape: headshape.Shape
    settings: signalsref.HeadSettings
    refused: int = 0  # sessions of pictures that the tool refused before this one

    def table(self, signals=()):
        return dataclasses.replace(hr.table(self.calibration, self.shape, NAMES), signals=tuple(signals))

    def fit(self, drawn: hr.Drawn, likelihood=None, **more) -> np.ndarray:
        return hr.cpp(self.folder, hr.keypoints(drawn, likelihood), drawn.status, self.settings, more.pop("the_table", self.table()),
                      self.folder / "rig.calibration.json", self.folder / "shape.json", **more)


def make_calibration(folder: Path, seed: int):
    """Drawn pictures of the board, held as docs/calibrating.md says, and what the tool makes of them. Pictures it refuses are taken
    again, as a person would."""
    import cv2
    cv2.setNumThreads(1)
    board = calibrate.load_board(boards.BOARD_FILE)
    for refused in range(10):
        rng = np.random.default_rng([seed, refused])
        with tempfile.TemporaryDirectory(dir=folder) as pictures:
            boards.Drawer(cv2, board, tc.example(), rng).write(Path(pictures), tc.example(), boards.places(board, rng), rng)
            try:
                return calibrate.make(pictures, boards.BOARD_FILE, tc.RIG, folder / "rig.calibration.json", boards.MADE), refused
            except calibrate.CalibrateError as no:
                print(f"rig {seed}: refused, taken again: {no}", file=sys.stderr)
    raise SystemExit(f"rig {seed}: refused ten times")


def learn(folder: Path, calibration, seed: int, point_px: float, refused: int = 0, every: int = 1) -> Rig:
    """The shape from a film of the head, its points placed with the noise they have in a session; of `every` so many sets one."""
    sets, zero = films.film(seed=seed, noise_px=point_px, every=every)
    return with_shape(folder, calibration, headshape.from_video(sets, calibration, zero, name="simulated", version=1).shape, point_px, refused)


def with_shape(folder: Path, calibration, shape: headshape.Shape, point_px: float, refused: int = 0) -> Rig:
    shape = dataclasses.replace(shape, accepted_by_person=True)  # the person's step, in a simulation
    (folder / "shape.json").write_text(headshape.file_text(shape))
    return Rig(folder, calibration, shape, dataclasses.replace(hr.SETTINGS, point_px=point_px), refused)


def scan(folder: Path, calibration, seed: int, point_px: float) -> Rig:
    """The same calibration with a shape from a scan of the head: each point and each place of the zero marked off by the error the marks state."""
    rng, marks = np.random.default_rng([seed, 2]), films.marks()

    def off(mm, error) -> tuple:
        return tuple((np.array(mm) + rng.normal(0, error, 3)).tolist())
    marks = dataclasses.replace(marks, points=tuple(dataclasses.replace(p, mm=off(p.mm, p.error_mm)) for p in marks.points),
                                zero={k: (off(mm, error), error) for k, (mm, error) in marks.zero.items()})
    return with_shape(folder, calibration, headshape.from_marks(marks), point_px)


def make_rig(folder: Path, seed: int) -> Rig:
    made, refused = make_calibration(folder, seed)
    return learn(folder, made.calibration, seed, hr.SETTINGS.point_px, refused)


# ---- Heads, and how far off they are ---------------------------------------------------------------------------------


def short_way(degrees):
    return (degrees + 180) % 360 - 180


@dataclass
class Off:
    """Of the heads measured both with noise and without: (sets, 6) each, in `NUMBERS`' order. `share`: how many of all heads
    were measured."""

    chance: np.ndarray
    fixed: np.ndarray
    noise: np.ndarray  # stated of the chance
    error: np.ndarray  # stated of the total
    share: float

    @property
    def total(self) -> np.ndarray:
        return self.chance + self.fixed


def numbers(found: np.ndarray) -> np.ndarray:
    return np.concatenate([found["mm"], found["deg"]], axis=1).astype(float)


def compare(found: np.ndarray, clean: np.ndarray, heads: np.ndarray) -> Off:
    both = (found["state"] == 0) & (clean["state"] == 0)
    chance, fixed = numbers(found) - numbers(clean), numbers(clean) - heads
    for off in (chance, fixed):
        off[:, 3:] = short_way(off[:, 3:])
    noise, error = (np.concatenate([found[f"mm_{of}"], found[f"deg_{of}"]], axis=1).astype(float)[both] for of in ("noise", "error"))
    return Off(chance[both], fixed[both], noise, error, float((found["state"] == 0).mean()))


def noise(rng, shape, px: float, wander_s: float = 0.0) -> np.ndarray:
    """What is added to each point's x and y: apart from set to set, or wandering, the same size but forgotten in `wander_s`."""
    fresh = rng.normal(0, px, shape)
    if wander_s:
        keep = math.exp(-1 / (wander_s * RATE))
        for s in range(1, len(fresh)):
            fresh[s] = keep * fresh[s - 1] + math.sqrt(1 - keep**2) * fresh[s]
    return fresh


def missing(drawn: hr.Drawn, rng) -> hr.Drawn:
    """Each set without some of its points: from none to seven in ten."""
    kept = rng.random(drawn.seen.shape) < rng.uniform(0.3, 1, (len(drawn.seen), 1, 1))
    return dataclasses.replace(drawn, seen=drawn.seen & kept)


def guessed(drawn: hr.Drawn, share: float, rng) -> hr.Drawn:
    """This share of the hidden points that lie in the picture is given 30 px off, along x and along y, as if well seen."""
    size = np.array([[c.width_px, c.height_px] for c in tc.example().cameras])[None, :, None]
    with np.errstate(invalid="ignore"):
        inside = ((drawn.pixels >= 0) & (drawn.pixels < size)).all(axis=3)
    guess = inside & ~drawn.seen & (rng.random(drawn.seen.shape) < share)
    return dataclasses.replace(drawn, pixels=drawn.pixels + guess[..., None] * rng.normal(0, 30, drawn.pixels.shape),
                               seen=drawn.seen | guess)


def cases(rig: Rig, heads: np.ndarray, rng) -> dict[str, dict[tuple, Off]]:
    """The heads with noise, points missing, and hidden points guessed; by each camera set."""
    true = hr.draw(heads)
    seen = true.moved(noise(rng, true.pixels.shape, rig.settings.point_px))
    clean = {slots: rig.fit(true.only(slots)) for slots in CAMERAS}
    out = {}
    for name, drawn in (("noise alone", seen), ("points missing", missing(seen, rng)),
                        ("one hidden point in ten guessed", guessed(seen, 0.1, rng)), ("every hidden point guessed", guessed(seen, 1, rng))):
        out[name] = {slots: compare(rig.fit(drawn.only(slots)), clean[slots], heads) for slots in CAMERAS}
    return out


def within(off: np.ndarray, error: np.ndarray, times: float) -> np.ndarray:
    return (np.abs(off) <= times * error).mean(axis=0)


def root_mean_square(values: np.ndarray, axis=0):
    return np.sqrt(np.mean(np.square(values), axis=axis))


# ---- The design's table ----------------------------------------------------------------------------------------------

#: Section 4 of the design: (row, mm lower, cameras, what the design says straight, turned 60 and turned 90).
DESIGN = (("Usual place", 0, hr.FACES, ("about 2", "about 2", "about 3")),
          ("6 cm lower", 60, hr.FACES, ("about 2.5", "about 2", "3 to 4")),
          ("8 cm lower", 80, hr.FACES, ("about 2.5", "about 2.5", "4 to 12")),
          ("Side cameras alone, usual place", 0, (LEFT, RIGHT), ("5 to 6", "about 2", "3 to 4")),
          ("Front camera alone, usual place", 0, (FRONT,), ("about 5", "6 to 8", "no angle")))
TURNS = (0, 60, 90)


def scanned(rig: Rig, seed: int, heads: np.ndarray, rng) -> dict:
    """With a shape from a scan: the heads with noise alone by each camera set, and the signals of a head at rest and of one that turns."""
    rig = scan(rig.folder, rig.calibration, seed, rig.settings.point_px)
    true = hr.draw(heads)
    seen = true.moved(noise(rng, true.pixels.shape, rig.settings.point_px))
    return {"heads": {s: compare(rig.fit(seen.only(s)), rig.fit(true.only(s)), heads) for s in CAMERAS},
            "rest": at_rest(rig, POSES, rng), "turning": turning(rig, rng), "far enough": far_enough(rig, [seed, 4]),
            "flickering": flickering(rig, np.random.default_rng([seed, 5]))}


def design_cells(rig: Rig, count: int, rng) -> dict[tuple[int, int], Off]:
    """`count` heads for each cell of the design's table, half turned to each side."""
    out = {}
    for row, (_, lower, slots, _) in enumerate(DESIGN):
        for turn in TURNS:
            heads = np.zeros((count, 6))
            heads[:, 1], heads[:, 3] = -lower, turn * np.where(np.arange(count) % 2, 1, -1)
            true = hr.draw(heads).only(slots)
            seen = true.moved(noise(rng, true.pixels.shape, rig.settings.point_px))
            out[row, turn] = compare(rig.fit(seen), rig.fit(true), heads)
    return out


# ---- A session in time: do the signals call noise a movement? ---------------------------------------------------------

SIGNALS = {
    "still, 10 mm and 10 deg over 0.2 s": {"kind": "head_still", "within_mm": 10, "within_deg": 10, "for_ms": 200},
    "still, 2 mm and 2 deg over 0.5 s": {"kind": "head_still", "within_mm": 2, "within_deg": 2, "for_ms": 500},
    "turning, 50 deg/s over 0.2 s": {"kind": "head_turning", "faster_deg_s": 50, "window_ms": 200, "way": "any"},
    "turning, 5 deg/s over 0.5 s": {"kind": "head_turning", "faster_deg_s": 5, "window_ms": 500, "way": "any"},
}
ERROR_MOST = 2.0  # of each of them, mm and degrees
WANDER_S = (0.0, 0.1, 1.0, 10.0)
MOST = np.array([30, 30, 30, 60, 25, 15])  # a pose at rest is up to so far from straight, mm and degrees
POSES, POSE_S, SETTLE_S = 3, 6.0, 1.0  # each pose is held so long; its first second still looks back at the one before


def signal_states(rig: Rig, drawn: hr.Drawn) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The heads found over sets that follow each other, and each signal's state and reason."""
    short = [f"s{k}" for k in range(len(SIGNALS))]
    keys = {"error_most": ERROR_MOST, "on_after_ms": 0.0, "off_after_ms": 0.0}
    text = rp.toml_text(rp.SOUND, {k: {**rule, **keys} for k, rule in zip(short, SIGNALS.values())})
    text += hr.head_text(rig.settings).removeprefix(rp.toml_text(rp.SOUND, {}))
    found = rig.fit(drawn, the_table=rig.table(short), text=text)
    out = np.frombuffer((rig.folder / "out.bin").read_bytes(), rp._out_dtype(0, len(short)))["signals"]
    return found, out["state"], out["why"]


def without_front(drawn: hr.Drawn) -> hr.Drawn:
    """The front camera in every second set only."""
    status = drawn.status.copy()
    status[1::2, FRONT] = Status.NOT_DUE
    return dataclasses.replace(drawn, status=status)


def at_rest(rig: Rig, poses: int, rng, wander=WANDER_S) -> dict:
    """A head that holds still at each of some poses, by how fast the points' errors wander, and with the front camera in
    every set or every second one: how often each signal says what, and the chance error."""
    each = int(POSE_S * RATE)
    heads = np.repeat(rng.uniform(-MOST, MOST, (poses, 6)), each, axis=0)
    counts = np.tile(np.arange(each) >= SETTLE_S * RATE, poses)
    true, out = hr.draw(heads), {}
    for wander_s in wander:
        seen = true.moved(np.concatenate([noise(rng, (each, *true.pixels.shape[1:]), rig.settings.point_px, wander_s)
                                          for _ in range(poses)]))
        for half in (False, True):
            cut = without_front if half else lambda d: d
            found, state, _ = signal_states(rig, cut(seen))
            clean = rig.fit(cut(true))
            turn_off = short_way(found["deg"][:, 0].astype(float) - clean["deg"][:, 0])  # NaN where one was not measured
            out[wander_s, half] = compare(found, clean, heads), state[counts], turn_off.reshape(-1, round(RATE)).mean(axis=1)
    return out


def flickering(rig: Rig, rng, share: float = 0.05) -> np.ndarray:
    """A head at rest, as `at_rest` holds it, seen by the side cameras alone, each point under the floor in this share of the sets, each by itself:
    each signal's state."""
    each = int(POSE_S * RATE)
    true = hr.draw(np.repeat(rng.uniform(-MOST, MOST, (POSES, 6)), each, axis=0)).only((LEFT, RIGHT))
    seen = true.moved(noise(rng, true.pixels.shape, rig.settings.point_px))
    seen = dataclasses.replace(seen, seen=seen.seen & (rng.random(seen.seen.shape) >= share))
    return signal_states(rig, seen)[1][np.tile(np.arange(each) >= SETTLE_S * RATE, POSES)]


def turning(rig: Rig, rng, deg_s: float = 100.0) -> tuple[np.ndarray, np.ndarray]:
    """A head that turns to and fro, 40 degrees to each side: each signal's state in the sets whose last half second held no turning
    back, and the same with the front camera in every second set."""
    return tuple(states for states, _ in turning_session(rig, rng, deg_s))


def turning_session(rig: Rig, rng, deg_s: float = 100.0) -> list[tuple[np.ndarray, np.ndarray]]:
    """`turning`'s states, and the largest fit error stated in that whole session for each of the six numbers."""
    at, a_set = np.arange(3200), deg_s / RATE  # degrees a set
    phase = at * a_set % 160.0
    heads = np.zeros((len(at), 6))
    heads[:, 3] = np.where(phase < 80, phase, 160 - phase) - 40.0
    clear = (phase % 80 >= RATE / 2 * a_set) & (at * a_set > 160)
    seen = hr.draw(heads)
    seen = seen.moved(noise(rng, seen.pixels.shape, rig.settings.point_px))
    out = []
    for drawn in (seen, without_front(seen)):
        found, state, _ = signal_states(rig, drawn)
        out.append((state[clear], np.nanmax(np.concatenate([found["mm_fit"], found["deg_fit"]], axis=1), axis=0)))
    return out


#: How many errors of a difference the turn below goes beyond the promised one. At just the promised movement the errors decide, and "off" is an even
#: chance. One normal error in ten is below -1.28, so with this 90 of 100 are off, the test's limit, even if every head's error were the
#: largest. It is this measurement's, and no part of the contract.
MARGIN = 1.2816


def least_turn(within_deg: float, for_ms: float, fit_deg: float) -> float:
    """How fast, degrees a second, a head must turn for `head_still` to be "off" in 90 of 100 sets: over `for_ms` by `within_deg` and 5 errors of a
    difference more, as docs/contracts/signals.md promises it, and by `MARGIN` of them, all by the largest fit error stated."""
    return (within_deg + (signalsref.BEYOND_NOISE + MARGIN) * np.sqrt(2) * fit_deg) / for_ms * 1000


LOOSE = "still, 10 mm and 10 deg over 0.2 s"


def far_enough(rig: Rig, seed) -> tuple[float, list[np.ndarray]]:
    """A head that turns at 100 degrees a second, or as much faster as `LOOSE` needs to promise "off", by the largest fit error of the turn that the session itself states: the
    speed, and what `LOOSE` says with the front camera in every set and in every second one. Refused where that error is above
    `error_most`: there the signal promises nothing, and a faster turn would only hide an error stated far too large."""
    rule, turn, name = SIGNALS[LOOSE], NUMBERS.index("turn"), list(SIGNALS).index(LOOSE)
    deg_s, least, most = 0.0, 100.0, least_turn(rule["within_deg"], rule["for_ms"], ERROR_MOST)
    while least > deg_s:  # again when the faster turn stated a larger error, for the contract then asks for more
        deg_s = least
        session = turning_session(rig, np.random.default_rng(seed), deg_s)
        largest = max(fit[turn] for _, fit in session)
        least = least_turn(rule["within_deg"], rule["for_ms"], largest)
        if least > most:
            raise ValueError(f"the session states a fit error of the turn of {largest:.2f} degrees, above the signal's error_most of {ERROR_MOST:g}: "
                             f"it promises nothing there, and no turn of more than {most:.0f} degrees a second is tried")
    return deg_s, [states[:, name] for states, _ in session]


def stereoscope(rig: Rig, rng) -> tuple[int, int]:
    """With it in, the three face cameras are blocked: how many heads or signals are anything but "not measured: blocked"."""
    drawn = hr.draw(hr.random_heads(300, int(rng.integers(1 << 30))))
    drawn.status[:, list(hr.FACES)] = Status.BLOCKED
    found, state, why = signal_states(rig, drawn)
    return int(((found["state"] != 2) | (found["why"] != 10)).sum() + ((state != 2) | (why != 10)).sum()), found.size + state.size


# ---- The sweep -------------------------------------------------------------------------------------------------------


def one_rig(seed: int, heads: int) -> dict:
    with tempfile.TemporaryDirectory() as folder:
        rng = np.random.default_rng([seed, 1])
        rig = make_rig(Path(folder), seed)
        straight = np.zeros((1, 6))
        ahead = compare(*(rig.fit(hr.draw(straight)),) * 2, straight)
        of, zero = rig.calibration, rig.shape
        out = {"refused": rig.refused, "straight": ahead.fixed[0], "stated": np.sqrt(ahead.error[0]**2 - ahead.noise[0]**2),  # with the points' errors
               "of the calibration": np.array([*of.place_error_mm, *(of.direction_error_deg[k] for k in (1, 0, 2))]),
               "of the zero": np.array([*(zero.zero_error_mm,) * 3, *zero.zero_error_deg]),
               "cases": cases(rig, hr.random_heads(heads, seed + 1000), rng), "design": design_cells(rig, heads // 5, rng),
               "rest": at_rest(rig, POSES, rng), "turning": turning(rig, rng), "blocked": stereoscope(rig, rng), "flickering": flickering(rig, np.random.default_rng([seed, 6]))}
        rough = learn(rig.folder, rig.calibration, seed, DESIGN_PX)
        out["design, 1 mm"] = design_cells(rough, heads // 5, rng)
        out["scan"] = scanned(rig, seed, hr.random_heads(heads, seed + 2000), np.random.default_rng([seed, 3]))
        return out


def joined(offs: list[Off]) -> Off:
    return Off(*(np.concatenate([getattr(o, k) for o in offs]) for k in ("chance", "fixed", "noise", "error")),
               float(np.mean([o.share for o in offs])))


def hundred(shares) -> str:
    return " | ".join(f"{100 * s:.1f}" for s in shares)


def few(values) -> str:
    return " | ".join(f"{v:.2f}" for v in values)


HEAD = "| Cameras | " + " | ".join(NUMBERS) + " |\n|---|" + "---:|" * 6


def said(states: np.ndarray) -> str:
    return " | ".join(" / ".join(f"{100 * (states[:, k] == v).mean():.1f}" for v in (1, 0, 2)) for k in range(len(SIGNALS)))


def rest_table(rests: list[dict]) -> str:
    rows = [f"| {f'forgotten in {wander_s:g} s' if wander_s else 'new in each set'} | {'every second set' if half else 'every set'} | "
            f"{said(np.concatenate([r[wander_s, half][1] for r in rests]))} |" for wander_s, half in rests[0]]
    return "\n".join(["| Errors | Front camera | " + " | ".join(SIGNALS) + " |", "|---|---|" + "---:|" * len(SIGNALS), *rows])


def turning_table(turns: list) -> str:
    rows = [f"| {name} | {said(np.concatenate([t[k] for t in turns]))} |" for k, name in enumerate(("every set", "every second set"))]
    return "\n".join(["| Front camera | " + " | ".join(SIGNALS) + " |", "|---|" + "---:|" * len(SIGNALS), *rows])


def total_table(offs: dict[tuple, Off]) -> str:
    lines = [HEAD.replace(" tilt |\n", " tilt | **place** | **angles** |\n") + "---:|---:|"]
    for s, name in CAMERAS.items():
        shares = within(offs[s].total, offs[s].error, 2)
        lines.append(f"| {name} | {hundred(shares)} | {hundred((shares[:3].mean(), shares[3:].mean()))} |")
    return "\n".join(lines)


def tables(rigs: list[dict], heads: int) -> str:
    lines: list[str] = []
    add = lines.append
    sent = {case: {s: joined([r["cases"][case][s] for r in rigs]) for s in CAMERAS} for case in rigs[0]["cases"]}
    plain = sent["noise alone"]
    add(f"{len(rigs)} rigs, {heads} heads each, turned up to 120 degrees, nodded up to 40, tilted up to 30, up to 60 mm from the usual "
        f"place along each axis. Points placed with {hr.SETTINGS.point_px:g} px of noise, x and y each, as the setting says.\n")

    add("## 1. The chance error against the stated noise\n\nOf 100 heads, how many have a chance error within twice the noise the message "
        "states (`mm_noise`, `deg_noise`). The rule: 90 to 99.\n\n" + HEAD)
    for s, name in CAMERAS.items():
        add(f"| {name} | {hundred(within(plain[s].chance, plain[s].noise, 2))} |")
    each = np.array([[within(o.chance, o.noise, 2) for o in r["cases"]["noise alone"].values()] for r in rigs])
    add(f"\nThe lowest and the highest of any one rig: {100 * each.min():.1f} and {100 * each.max():.1f}.\n")

    add("## 2. How large each part is\n\nRoot mean square over all heads, mm and degrees.\n\n| Cameras | Measured, of 100 | | "
        + " | ".join(NUMBERS) + " |\n|---|---:|---|" + "---:|" * 6)
    for s, name in CAMERAS.items():
        for part, words in (("noise", "**noise, stated**"), ("chance", "chance"), ("fixed", "fixed"), ("total", "total"),
                            ("error", "**total error, stated**")):
            first = f"| {name} | {100 * plain[s].share:.1f}" if part == "noise" else "| | "
            add(f"{first} | {words} | {few(root_mean_square(getattr(plain[s], part)))} |")

    add("\n## 3. The total error against the stated one\n\nOf 100 heads, how many lie within twice the total error the message states "
        "(`mm_error`, `deg_error`) of the true one. The rule, for the place and for the angles, each over its three numbers: 90 to 99. "
        f"The offset is one a rig, so with three cameras these are nearly the shares of {len(rigs)} rigs: chance alone moves each number by "
        "about 3 and a mean of three by about 2.\n\n" + total_table(plain))
    add("\nThe same against twice the stated noise alone, which is not made for it:\n\n" + HEAD)
    for s, name in CAMERAS.items():
        add(f"| {name} | {hundred(within(plain[s].total, plain[s].noise, 2))} |")

    straight, stated, frame, zero = (np.array([r[k] for r in rigs]) for k in ("straight", "stated", "of the calibration", "of the zero"))
    add("\n## 4. The fixed offset, one a rig\n\nThe head at the usual place, straight, without noise, all cameras.\n\n| | "
        + " | ".join(NUMBERS) + " |\n|---|" + "---:|" * 6)
    add(f"| root mean square over the rigs | {few(root_mean_square(straight))} |")
    add(f"| mean | {few(straight.mean(axis=0))} |")
    add(f"| largest | {few(np.abs(straight).max(axis=0))} |")
    add(f"| stated: the calibration's file | {few(root_mean_square(frame))} |")
    add(f"| stated: the shape's file, its zero | {few(root_mean_square(zero))} |")
    add(f"| stated: both and the shape's points, in the total error | {few(root_mean_square(stated))} |")
    for times in (1, 2):
        add(f"| rigs within {times} stated error{'s' * (times > 1)} | " + " | ".join(str(n) for n in (np.abs(straight) <= times * stated).sum(axis=0)) + " |")
    add(f"\nSessions of board pictures that the tool refused, and that were taken again: {sum(r['refused'] for r in rigs)}.\n")

    add("## 5. Heads sent as measured, more than 4 stated errors off\n\nIn any of the six numbers. By chance: the chance error against "
        "the stated noise. In total: the total one against the total error.\n\n| Case | Cameras | Sent | By chance | In total |\n|---|---|---:|---:|---:|")
    for case, found in sent.items():
        for s, name in CAMERAS.items():
            o = found[s]
            far = [int((np.abs(v) > 4 * e).any(axis=1).sum()) for v, e in ((o.chance, o.noise), (o.total, o.error))]
            add(f"| {case} | {name} | {len(o.noise)} | {far[0]} | {far[1]} |")

    for key, px in (("design", hr.SETTINGS.point_px), ("design, 1 mm", DESIGN_PX)):
        add(f"\n## {'6' if key == 'design' else '7'}. Beside the design's table, points placed to {px:g} px\n\n"
            "The worst of the three angles, one standard deviation, degrees: chance / total (heads measured, of 100).\n\n| | | Straight | "
            "Turned 60 | Turned 90 |\n|---|---|---:|---:|---:|")
        for row, (name, _, _, says) in enumerate(DESIGN):
            cells = []
            for turn in TURNS:
                o = joined([r[key][row, turn] for r in rigs])
                worst = [root_mean_square(v[:, 3:]).max() for v in (o.chance, o.total)] if len(o.noise) else None
                cells.append((f"{worst[0]:.2f} / {worst[1]:.2f}" if worst else "no angle") + f" ({100 * o.share:.0f})")
            add(f"| {name} | design | {' | '.join(says)} |\n| | here | {' | '.join(cells)} |")

    add("\n## 8. A head at rest\n\nHeld still at " + f"{POSES} poses a rig, {POSE_S - SETTLE_S:g} s each." + " The points' errors, always 2 px, are new in each set, or wander and are "
        "forgotten in the time given. Of 100 sets, how many say on / off / not measured. A head at rest is never truly \"off\" for still, "
        "nor \"on\" for turning.\n")
    add(rest_table([r["rest"] for r in rigs]))
    add("\nTheir chance errors: of 100 heads, how many are within twice the stated noise; and the turn's chance error, "
        "degrees, that is left in a mean over 1 s (100 sets), beside the stated noise of one set.\n\n| Errors | Front camera | "
        + " | ".join(NUMBERS) + " | turn: mean over 1 s | turn: stated noise |\n|---|---|" + "---:|" * 8)
    for (wander_s, half) in rigs[0]["rest"]:
        o = joined([r["rest"][wander_s, half][0] for r in rigs])
        mean = np.sqrt(np.nanmean(np.concatenate([r["rest"][wander_s, half][2] for r in rigs]) ** 2))
        add(f"| {f'forgotten in {wander_s:g} s' if wander_s else 'new in each set'} | {'every second set' if half else 'every set'} | "
            f"{hundred(within(o.chance, o.noise, 2))} | {mean:.2f} | {root_mean_square(o.noise)[3]:.2f} |")

    add("\n## 9. A head that turns at 100 degrees a second\n\nOf 100 sets, how many say on / off / not measured.\n")
    add(turning_table([r["turning"] for r in rigs]))
    wrong, asked = (sum(r["blocked"][k] for r in rigs) for k in (0, 1))
    add(f"\n## 10. With the stereoscope in\n\nThe three face cameras are blocked. Heads and signals that said anything but \"not measured: "
        f"blocked\": {wrong} of {asked}.")

    from_scan = {s: joined([r["scan"]["heads"][s] for r in rigs]) for s in CAMERAS}
    straight = from_scan[hr.FACES]
    add("\n## 11. With a shape from a scan\n\nThe same rigs. Each has a scan of its own, whose points and places of the zero were marked off by as "
        "much as the marks state: here 0.5 to 2 mm, and that stays the same in every set.\n\nOf 100 heads, how many have a chance error "
        "within twice the stated noise. The rule: 90 to 99.\n\n" + HEAD)
    for s, name in CAMERAS.items():
        add(f"| {name} | {hundred(within(from_scan[s].chance, from_scan[s].noise, 2))} |")
    add("\nOf 100 heads, how many lie within twice the stated total error of the true one. The rule, for the place and for the angles: 90 to 99.\n\n"
        + total_table(from_scan))
    add("\nHow large each part is with all three cameras, root mean square, mm and degrees.\n\n" + HEAD.replace("Cameras", " "))
    for part, words in (("noise", "**noise, stated**"), ("chance", "chance"), ("fixed", "fixed"), ("total", "total"), ("error", "**total error, stated**")):
        add(f"| {words} | {few(root_mean_square(getattr(straight, part)))} |")
    add("\nA head at rest, as in section 8: on / off / not measured, of 100 sets.\n\n" + rest_table([r["scan"]["rest"] for r in rigs]))
    add("\nA head that turns at 100 degrees a second, as in section 9.\n\n" + turning_table([r["scan"]["turning"] for r in rigs]))
    fast = [r["scan"]["far enough"] for r in rigs]
    add(f"\nA head that turns as far as the contract needs to promise \"off\" for {LOOSE}, and {MARGIN:.2f} errors of a difference more, worked out for each rig from the largest fit error of its own session: "
        f"{min(f[0] for f in fast):.0f} to {max(f[0] for f in fast):.0f} degrees a second. The rule: off in more than 90 of 100 sets.\n\n"
        "| Front camera | on / off / not measured | the lowest rig's off |\n|---|---:|---:|")
    for k, name in enumerate(("every set", "every second set")):
        states = [f[1][k] for f in fast]
        add(f"| {name} | {' / '.join(f'{100 * (np.concatenate(states) == v).mean():.1f}' for v in (1, 0, 2))} | "
            f"{100 * min((s == 0).mean() for s in states):.1f} |")
    add("\nA head at rest, seen by the side cameras alone, each point under the likelihood's floor in 5 of 100 sets, each by itself.\n\n| Shape | "
        + " | ".join(SIGNALS) + " |\n|---|" + "---:|" * len(SIGNALS))
    for name, of in (("from a scan", [r["scan"] for r in rigs]), ("from video", rigs)):
        add(f"| {name} | {said(np.concatenate([r['flickering'] for r in of]))} |")
    false = sum(int((states[:, k] == (0 if name.startswith("still") else 1)).sum()) for r in rigs for rest in (r, r["scan"])
                for states in (*(s for _, s, _ in rest["rest"].values()), rest["flickering"]) for k, name in enumerate(SIGNALS))
    add(f"\nSections 8 and 11 together: sets in which a head at rest was said to move or to turn: {false}.")
    return "\n".join(lines) + "\n"


def commit() -> str:
    def git(*args) -> str:
        return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=True).stdout.strip()
    return git("rev-parse", "--short=12", "HEAD") + (" with changes that are not committed" if git("status", "--porcelain", "-uno") else "")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--rigs", type=int, default=20)
    parser.add_argument("--heads", type=int, default=1000)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args(argv)
    if args.out.exists():
        parser.error(f"{args.out}: is there already")
    made_by = commit()
    with ProcessPoolExecutor(args.workers) as pool:
        rigs = list(pool.map(one_rig, range(1, args.rigs + 1), [args.heads] * args.rigs))
    title = (f"# Simulation: the head's errors against the truth, the tables ({datetime.date.today().isoformat()})\n\n"
             "**A simulation: invented head, drawn boards, noise from a random number generator. No camera, no animal.** Written by "
             f"`tools/measure_head.py --rigs {args.rigs} --heads {args.heads}` at commit {made_by}. What it means is in the record beside it. "
             "No time was measured.\n\n")
    args.out.write_text(title + tables(rigs, args.heads))
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
