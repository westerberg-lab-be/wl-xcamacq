"""The camera files (`cameras/<model>.toml`) and the rig files (`rig/<rig>.toml`), read in Python.

Every number of a camera comes from its file, never from the code. The rules are written at the head of
`cameras/example.toml` and `rig/example.toml`; the C++ reading, `load_rig`, is the plan's Task 3b's and refuses the same
files with the same words. Every error names the file and the key, the way wl-xeyes' camera files do.
"""

from __future__ import annotations

import math
import tomllib
from dataclasses import dataclass
from pathlib import Path

from wl_xspectator.message import SLOTS, Status

ROLES = ("face_left", "face_right", "body_left", "body_right", "face_front")
MAX_PAIRS = 2
MAX_NAME_BYTES = 16  # a pair's name, as the signals message holds it
PIXEL_FORMATS = {"mono8": (8,), "mono10p": (10,), "mono12p": (12,), "mono16": (10, 12, 16)}
LINES = 16  # a record's `lines` is 16 bits
MAX_SIDE = 65535  # a record's `width` and `height` are 16 bits


class RigError(ValueError):
    """A camera or rig file that cannot be read as one. The message starts with the file."""


@dataclass(frozen=True)
class CameraFile:
    name: str
    width_px: int
    height_px: int
    rate_hz: float
    exposure_ms: float
    bits: int
    pixel_format: str
    pixel_um: float
    read_noise_e: float
    well_e: float
    dn_per_e: float
    qe_940: float
    barcode_line: int
    image_delay_ms: tuple[float, float] | None  # least and most, from the exposure's end to the image's arrival


@dataclass(frozen=True)
class Slot:
    slot: int
    role: str
    file: Path  # the camera's file, resolved
    serial: str  # "" until a camera is chosen
    camera: CameraFile
    every: int  # it is triggered on each `every`-th set, set 0 included
    blocked_by_stereoscope: bool  # the stereoscope, when it is in, stands in its view


@dataclass(frozen=True)
class Pair:
    name: str
    slots: tuple[int, int]


@dataclass(frozen=True)
class Rig:
    path: Path
    slots: tuple[Slot, ...]  # one a camera, slot k at index k
    pairs: tuple[Pair, ...]
    stereoscope: bool  # it is in, in this session

    def status_due(self, slot: int, set_: int) -> Status:
        """What the rig's setup alone says of `slot` in set `set_`: blocked, not due, or measured, which a frame that is
        missing or cannot be read still makes something else. A blocked camera is blocked in every set."""
        camera = self.slots[slot]
        if self.stereoscope and camera.blocked_by_stereoscope:
            return Status.BLOCKED
        return Status.MEASURED if set_ % camera.every == 0 else Status.NOT_DUE


class _Values:
    """One table's values, each asked for once by name; what nobody asked for is refused."""

    def __init__(self, where: str, table: dict):
        self.where, self.table, self.asked = where, table, set()

    def fail(self, why: str):
        raise RigError(f"{self.where}: {why}")

    def get(self, key: str, required: bool = True):
        self.asked.add(key)
        if key not in self.table:
            if required:
                self.fail(f"missing: {key}")
            return None
        return self.table[key]

    def text(self, key: str) -> str:
        value = self.get(key)
        if not isinstance(value, str):
            self.fail(f"{key} is not text")
        return value

    def whole(self, key: str) -> int:
        value = self.get(key)
        if type(value) is not int:
            self.fail(f"{key} is not a whole number")
        return value

    def positive_whole(self, key: str) -> int:
        value = self.whole(key)
        if value <= 0:
            self.fail(f"{key} is not above 0")
        return value

    def flag(self, key: str) -> bool:
        value = self.get(key)
        if not isinstance(value, bool):
            self.fail(f"{key} is not true or false")
        return value

    def positive(self, key: str) -> float:
        value = self.get(key)
        if type(value) not in (int, float):
            self.fail(f"{key} is not a number")
        if not (math.isfinite(value) and value > 0):
            self.fail(f"{key} is not above 0")
        return float(value)

    def refuse_the_rest(self) -> None:
        for key in self.table:
            if key not in self.asked:
                self.fail(f"unknown: {key}")


def _parsed(path: Path, where: str) -> dict:
    try:
        text = path.read_bytes().decode()
    except (OSError, UnicodeDecodeError):
        raise RigError(f"{where}: cannot be read") from None
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise RigError(f"{where}: is not TOML: {e}") from None


def load_camera(path: str | Path, where: str | None = None) -> CameraFile:
    """A camera file. `where` is what an error calls it: the file, or a rig's slot and the file."""
    path = Path(path)
    values = _Values(where or str(path), _parsed(path, where or str(path)))
    name = values.text("name")
    width, height = values.positive_whole("width_px"), values.positive_whole("height_px")
    for key, side in (("width_px", width), ("height_px", height)):
        if side > MAX_SIDE:
            values.fail(f"{key} is above {MAX_SIDE}")
    rate, exposure = values.positive("rate_hz"), values.positive("exposure_ms")
    bits = values.positive_whole("bits")
    pixel_format = values.get("pixel_format")
    if pixel_format not in PIXEL_FORMATS:
        values.fail("pixel_format is not mono8, mono10p, mono12p or mono16")
    pixel_um, read_noise = values.positive("pixel_um"), values.positive("read_noise_e")
    well, dn_per_e = values.positive("well_e"), values.positive("dn_per_e")
    qe = values.positive("qe_940")
    if qe > 1:
        values.fail("qe_940 is not above 0 and at most 1")
    line = values.get("barcode_line")
    if type(line) is not int or not 0 <= line < LINES:
        values.fail(f"barcode_line is not a line from 0 to {LINES - 1}")
    delay = values.get("image_delay_ms", required=False)
    if delay is not None:
        if not (isinstance(delay, list) and len(delay) == 2 and all(type(d) in (int, float) for d in delay)
                and 0 <= delay[0] <= delay[1] < 1000):
            values.fail("image_delay_ms is not two numbers of ms, at least and at most")
        delay = (float(delay[0]), float(delay[1]))
    values.refuse_the_rest()
    if bits not in PIXEL_FORMATS[pixel_format]:
        values.fail(f"bits = {bits} cannot be sent as {pixel_format}: mono8 is 8 bits, mono10p 10, mono12p 12, "
                    "mono16 10, 12 or 16")
    return CameraFile(name, width, height, rate, exposure, bits, pixel_format, pixel_um, read_noise, well, dn_per_e,
                      qe, line, delay)


def load_rig(path: str | Path) -> Rig:
    """A rig file and the camera file of each slot."""
    path = Path(path)
    where = str(path)
    top = _Values(where, _parsed(path, where))
    cameras, pairs = top.get("camera"), top.get("pair", required=False) or []
    session = top.get("session")
    top.refuse_the_rest()
    if not isinstance(session, dict):
        top.fail("session is not a table")
    values = _Values(f"{where}: session", session)
    stereoscope = values.flag("stereoscope")
    values.refuse_the_rest()
    if not isinstance(cameras, list) or len(cameras) != SLOTS:
        top.fail(f"needs {SLOTS} [[camera]], not {len(cameras) if isinstance(cameras, list) else 'a list'}")
    slots: dict[int, Slot] = {}
    roles: set[str] = set()
    for k, table in enumerate(cameras):
        values = _Values(f"{where}: camera[{k}]", table)
        slot = values.get("slot")
        if type(slot) is not int or not 0 <= slot < SLOTS:
            values.fail(f"slot is not 0 to {SLOTS - 1}")
        if slot in slots:
            values.fail(f"slot {slot} is another camera's too")
        role = values.text("role")
        if role not in ROLES:
            values.fail("role is not " + ", ".join(ROLES[:-1]) + f" or {ROLES[-1]}")
        if role in roles:
            values.fail(f"role {role} is another camera's too")
        file = (path.parent / values.text("file")).resolve()
        serial = values.text("serial")
        every, blocked = values.positive_whole("every"), values.flag("blocked_by_stereoscope")
        values.refuse_the_rest()
        roles.add(role)
        slots[slot] = Slot(slot, role, file, serial, load_camera(file, f"{where}: camera[{k}]: {file}"),
                           every, blocked)
    if not isinstance(pairs, list) or len(pairs) > MAX_PAIRS:
        top.fail(f"has at most {MAX_PAIRS} [[pair]], not {len(pairs) if isinstance(pairs, list) else 'a list'}")
    named: list[Pair] = []
    for k, table in enumerate(pairs):
        values = _Values(f"{where}: pair[{k}]", table)
        name = values.text("name")
        if not name or len(name.encode()) > MAX_NAME_BYTES:
            values.fail(f"name is not 1 to {MAX_NAME_BYTES} bytes")
        if name in {p.name for p in named}:
            values.fail(f"name {name} is another pair's too")
        two = values.get("slots")
        if not (isinstance(two, list) and len(two) == 2 and all(type(s) is int and 0 <= s < SLOTS for s in two)
                and two[0] != two[1]):
            values.fail(f"slots are not two different slots, 0 to {SLOTS - 1}")
        values.refuse_the_rest()
        named.append(Pair(name, (two[0], two[1])))
    return Rig(path, tuple(slots[k] for k in range(SLOTS)), tuple(named), stereoscope)
