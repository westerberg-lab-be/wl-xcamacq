"""The C++ half of the head fit's tests: heads placed anywhere, what the face cameras see of them, and what
`xspectator_replay --head` finds from that. The points are placed and drawn by the shape, the design's rotation and
`Camera.sees_all`; which way each point's surface faces is the simulated head's (`tests/fixtures/head/outward.json`)."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

import signals_replay as rp
import test_calibration as tc
from wl_xspectator import headshape, message, signalsref, simhead
from wl_xspectator.message import SLOTS

FOLDER = rp.FIXTURES / "head"
HEAD = simhead.SimHead.load(FOLDER / "shape.json", FOLDER / "outward.json")
LEFT, RIGHT, FRONT = FACES = (0, 1, 4)
ALL_SETS = ((LEFT,), (RIGHT,), (FRONT,), (LEFT, RIGHT), (LEFT, FRONT), (RIGHT, FRONT), FACES)

FOUND = np.dtype([("state", "u1"), ("why", "u1"), ("flags", "u1"), ("cameras", "u1"), ("used", "u1"), ("left_out", "u1"),
                  ("zero", "<u2"), ("mm", "<f4", (3,)), ("mm_error", "<f4", (3,)), ("mm_fit", "<f4", (3,)), ("mm_noise", "<f4", (3,)),
                  ("deg", "<f4", (3,)), ("deg_error", "<f4", (3,)), ("deg_fit", "<f4", (3,)),
                  ("deg_noise", "<f4", (3,))])  # as a pulse record's 104 bytes
SETTINGS = signalsref.HeadSettings(0.5, 2.0, 6, 5.0, 200)  # the fixture's, ASSUMED


@dataclass
class Drawn:
    """What the cameras see: (sets, SLOTS, points, 2) pixels, whether each is seen, and each slot's status."""

    pixels: np.ndarray
    seen: np.ndarray
    status: np.ndarray

    def only(self, slots) -> Drawn:
        """The same with every other face camera lost."""
        status = self.status.copy()
        status[:, [k for k in FACES if k not in slots]] = message.Status.CAMERA_LOST
        return replace(self, status=status)

    def moved(self, px) -> Drawn:
        return replace(self, pixels=self.pixels + px)


def rotations(deg: np.ndarray) -> np.ndarray:
    return np.array([headshape.rotation(*angles) for angles in deg])


def draw(heads: np.ndarray, calibration=None, sim: simhead.SimHead = HEAD, shape_off=None) -> Drawn:
    """Each of `heads` (x, y, z mm, turn, nod, tilt degrees) in every face camera. `shape_off` (sets, points, 3), mm: how far
    each set's true head is from the shape file's."""
    calibration = calibration or tc.example()
    n, points = len(heads), len(sim.shape.names)
    R = rotations(heads[:, 3:])
    own = np.broadcast_to(sim.shape.places(), (n, points, 3)) + (0 if shape_off is None else shape_off)
    places = np.einsum("sij,spj->spi", R, own) + heads[:, None, :3]
    outward = np.einsum("sij,pj->spi", R, sim.outward)
    pixels, seen = np.full((n, SLOTS, points, 2), np.nan), np.zeros((n, SLOTS, points), bool)
    for k in FACES:
        camera = calibration.cameras[k]
        at = camera.sees_all(places.reshape(-1, 3))[0].reshape(n, points, 2)
        with np.errstate(invalid="ignore"):
            inside = ((at >= -0.5) & (at < np.array([camera.width_px, camera.height_px]) - 0.5)).all(axis=2)
        seen[:, k] = inside & (((camera.center() - places) * outward).sum(axis=2) > 0)
        pixels[:, k] = at
    status = np.zeros((n, SLOTS), np.uint8)
    status[:, 2:4] = message.Status.NOT_DUE
    return Drawn(pixels, seen, status)


def table(calibration=None, shape=HEAD.shape, names=None) -> message.Table:
    """The message's table: each face camera's model knows the shape's points, or `names`; the body cameras' nothing."""
    calibration = calibration or tc.example()
    names = shape.names if names is None else tuple(names)
    cameras = tuple(message.CameraEntry(k, c.role, "sim@1", names if k in FACES else ())
                    for k, c in enumerate(calibration.cameras))
    return message.Table(cameras, (), (), (), message.HeadEntry(shape.label, calibration.id))


def head_text(settings: signalsref.HeadSettings | None) -> str:
    """A signal file with no signal, and `[head]` when there are settings."""
    text = rp.toml_text(rp.SOUND, {})
    if settings is not None:
        text += "\n[head]\n" + "".join(f"{key} = {getattr(settings, key)!r}\n" for key in signalsref.HEAD_KEYS)
    return text


def keypoints(drawn: Drawn, likelihood=None) -> np.ndarray:
    """(sets, keypoints, 3) as the table orders them: likelihood 1 where seen and 0.05 where not, unless given."""
    likely = np.where(drawn.seen, rp.LIKELY, rp.UNLIKELY) if likelihood is None else likelihood
    full = np.concatenate([np.nan_to_num(drawn.pixels, nan=-1e4), likely[..., None]], axis=3).astype(np.float32)
    full[drawn.status != 0] = (np.nan, np.nan, 0)
    return full[:, FACES].reshape(len(full), -1, 3)


def rig_text() -> str:
    return json.dumps([{"role": s.role, "serial": s.serial, "width_px": s.camera.width_px, "height_px": s.camera.height_px}
                       for s in tc.RIG.slots])


def cpp(folder: Path, points: np.ndarray, status: np.ndarray, settings=SETTINGS, the_table=None,
        calibration: Path | None = tc.EXAMPLE, shape: Path | None = FOLDER / "shape.json", text: str | None = None) -> np.ndarray:
    """Each set's head as C++ finds it, in `FOUND`'s fields. Raises `signals_replay.Refused` with the key at fault."""
    assert rp.REPLAY.exists(), f"{rp.REPLAY} is not built: build the C++ first (CHECKPOINT.md)"
    the_table = the_table or table()
    records = np.zeros(len(points), rp._set_dtype(points.shape[1], 0))
    records["set"], records["status"], records["keypoints"] = np.arange(len(points)), status, points
    (folder / "sets.bin").write_bytes(records.tobytes())
    (folder / "table.bin").write_bytes(rp.table_message(the_table))
    (folder / "signals.toml").write_text(head_text(settings) if text is None else text)
    (folder / "rig.json").write_text(rig_text())
    command = [str(rp.REPLAY), "--signals", str(folder / "signals.toml"), "--table", str(folder / "table.bin"), "--rate", "100", "--every", "1,1,1,1,1",
               "--sets", str(folder / "sets.bin"), "--out", str(folder / "out.bin"), "--head", str(folder / "heads.bin")]
    if calibration is not None:
        command += ["--calibration", str(calibration), "--rig", str(folder / "rig.json")]
    if shape is not None:
        command += ["--shape", str(shape)]
    done = subprocess.run(command, capture_output=True, text=True)
    if done.returncode == 2:
        raise rp.Refused(done.stderr.splitlines()[0], done.stderr)
    assert done.returncode == 0, done.stderr
    found = np.frombuffer((folder / "heads.bin").read_bytes(), FOUND)
    assert len(found) == len(points)
    return found


def head_files(folder: Path) -> list:
    """`xspectator_replay`'s options for the fixtures' calibration, its rig and the head shape."""
    (folder / "rig.json").write_text(rig_text())
    return ["--calibration", tc.EXAMPLE, "--rig", folder / "rig.json", "--shape", FOLDER / "shape.json"]


def off(found: np.ndarray, heads: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """How far each head found is from the true one: mm and degrees, (sets, 3) each, the angles the short way round."""
    return found["mm"] - heads[:, :3], (found["deg"] - heads[:, 3:] + 180) % 360 - 180


def random_heads(n: int, seed: int, sideways=60.0) -> np.ndarray:
    """Heads all over the brief's range: turns to 120, nods to 40 and tilts to 30 degrees either way; places `sideways` mm
    around the usual one."""
    rng = np.random.default_rng(seed)
    most = np.array([sideways, sideways, sideways, 120, 40, 30])
    return rng.uniform(-most, most, (n, 6))
