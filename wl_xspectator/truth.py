"""The simulated rig's truth file (`docs/contracts/truth.md`): where every keypoint, and the head, really was, set by
set.

The simulated rig and the simulated head (`simhead.py`) write it; `TruthPose` (`include/xspectator/pose.hpp`) reads it in
C++, and the signals' judges read it here. Never in a session.
"""

from __future__ import annotations

import json
import struct
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from wl_xspectator.message import MAX_KEYPOINTS, MAX_NAME_BYTES, SLOTS

MAGIC = b"XSTR"
VERSION = 2
_PREFIX = struct.Struct("<4sHHI")  # magic, version, reserved (0), header JSON length
RECORD = np.dtype([("x", "<f4"), ("y", "<f4"), ("visible", "u1"), ("pad", "u1", (3,))])
assert _PREFIX.size == 12 and RECORD.itemsize == 12
HEAD = 6  # x, y, z, turn, nod, tilt
_HEAD_BYTES = 4 * HEAD


class TruthError(ValueError):
    """A truth file that breaks the contract. `field` names what was wrong."""

    def __init__(self, message: str, field: str = ""):
        super().__init__(message)
        self.field = field


@dataclass(frozen=True)
class Truth:
    first_trigger: int  # the simulation's trigger at which set 0 was taken
    slots: tuple[tuple[str, tuple[str, ...]], ...]  # one a slot: (role, keypoint names), slot k at index k
    x: np.ndarray  # (sets, keypoints in table order), float32, full-sensor pixels
    y: np.ndarray
    visible: np.ndarray  # (sets, keypoints), bool
    head: np.ndarray | None = None  # (sets, 6), float32: x, y, z, mm, and turn, nod, tilt, degrees; NaN with no head.
    #: None is written as no head in any set

    @property
    def sets(self) -> int:
        return self.x.shape[0]

    @property
    def keypoints(self) -> int:
        return sum(len(names) for _, names in self.slots)


def _check_slots(slots) -> None:
    if len(slots) != SLOTS:
        raise TruthError(f"slots: must be a list of {SLOTS}, slot k at index k", "slots")
    roles = [role for role, _ in slots]
    for k, (role, names) in enumerate(slots):
        if not isinstance(role, str) or not role or roles.count(role) != 1:
            raise TruthError(f"slots[{k}].role: is missing, not a name, or another slot's role too", f"slots[{k}].role")
        if len(names) > MAX_KEYPOINTS or len(set(names)) != len(names) or any(
            not isinstance(n, str) or not n or len(n.encode()) > MAX_NAME_BYTES for n in names
        ):
            raise TruthError(f"slots[{k}].keypoints: must be distinct names of 1 to 16 bytes, at most {MAX_KEYPOINTS}",
                             f"slots[{k}].keypoints")


def encode(truth: Truth) -> bytes:
    """The file's bytes."""
    _check_slots(truth.slots)
    shape = (truth.x.shape[0], truth.keypoints)
    if truth.x.shape != shape or truth.y.shape != shape or truth.visible.shape != shape:
        raise TruthError("x, y and visible must each be (sets, keypoints in table order)", "records")
    head = np.full((shape[0], HEAD), np.nan) if truth.head is None else truth.head
    if head.shape != (shape[0], HEAD):
        raise TruthError(f"head: must be (sets, {HEAD})", "head")
    _check_head(head)
    header = json.dumps(
        {
            "first_trigger": int(truth.first_trigger),
            "sets": int(shape[0]),
            "slots": [{"role": role, "keypoints": list(names)} for role, names in truth.slots],
        },
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode()
    records = np.zeros(shape, RECORD)
    records["x"], records["y"], records["visible"] = truth.x, truth.y, truth.visible.astype(np.uint8)
    heads = head.astype("<f4")
    heads[np.isnan(heads)] = np.nan  # one NaN, whatever its bits were
    body = np.concatenate([records.view(np.uint8).reshape(shape[0], -1), heads.view(np.uint8).reshape(shape[0], -1)],
                          axis=1)
    return _PREFIX.pack(MAGIC, VERSION, 0, len(header)) + header + body.tobytes()


def _check_head(head: np.ndarray) -> None:
    if not (np.isfinite(head).all(axis=1) | np.isnan(head).all(axis=1)).all():
        raise TruthError("head: a set's six numbers are neither all numbers nor all NaN", "head")


def write(path, truth: Truth) -> None:
    Path(path).write_bytes(encode(truth))


def decode(data: bytes) -> Truth:
    if len(data) < _PREFIX.size:
        raise TruthError("magic: is missing: file too short", "magic")
    magic, version, reserved, length = _PREFIX.unpack_from(data)
    if magic != MAGIC:
        raise TruthError("magic: is not XSTR", "magic")
    if version != VERSION:
        raise TruthError(f"version: is {version}, not {VERSION}", "version")
    if reserved != 0:
        raise TruthError("reserved: is not 0", "reserved")
    try:
        header = json.loads(data[_PREFIX.size : _PREFIX.size + length])
    except ValueError:
        raise TruthError("header: is not a JSON object", "header") from None
    if not isinstance(header, dict):
        raise TruthError("header: is not a JSON object", "header")
    for key in ("first_trigger", "sets"):
        if type(header.get(key)) is not int or header[key] < 0:
            raise TruthError(f"{key}: is missing, or not a whole number, 0 or more", key)
    if not isinstance(header.get("slots"), list):
        raise TruthError("slots: is missing or not a list", "slots")
    slots = tuple(
        (s.get("role") if isinstance(s, dict) else None, tuple(s.get("keypoints", ())) if isinstance(s, dict) else ())
        for s in header["slots"]
    )
    _check_slots(slots)
    keypoints = sum(len(names) for _, names in slots)
    body = data[_PREFIX.size + length :]
    sets, points_bytes = header["sets"], keypoints * RECORD.itemsize
    if len(body) != sets * (points_bytes + _HEAD_BYTES):
        raise TruthError(f"records: are {len(body)} bytes; the header says {sets * (points_bytes + _HEAD_BYTES)}",
                         "records")
    rows = np.frombuffer(body, np.uint8).reshape(sets, points_bytes + _HEAD_BYTES)
    records = np.frombuffer(rows[:, :points_bytes].tobytes(), RECORD).reshape(sets, keypoints)
    head = np.frombuffer(rows[:, points_bytes:].tobytes(), "<f4").reshape(sets, HEAD).copy()
    _check_head(head)
    if (records["visible"] > 1).any() or records["pad"].any():
        raise TruthError("records: a visible byte other than 0 or 1, or padding not 0", "records")
    return Truth(header["first_trigger"], slots, records["x"].copy(), records["y"].copy(),
                 records["visible"].astype(bool), head)


def read(path) -> Truth:
    return decode(Path(path).read_bytes())
