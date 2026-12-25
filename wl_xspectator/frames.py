"""One behavior camera's frame and what is known about it, on disk: the `XSFR` record (`docs/contracts/frame-record.md`).

wl-xeyes' raw video record of version 2 byte for byte, but with the magic `XSFR`, version 1, and byte 6 the camera's
slot. The simulated rig and `tools/make_footage.py` write these files and the program's footage player plays them. The
C++ reading, `pack_frame` and `unpack_frame`, is the plan's Task 3b's and is held to the same golden files.
"""

from __future__ import annotations

import struct
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from enum import IntEnum
from pathlib import Path

import numpy as np

from wl_xspectator.message import SLOTS

MAGIC = b"XSFR"
VERSION = 1
TRIGGERS_UNKNOWN = 2**64 - 1  #: `triggers` of a camera that does not count them
GAIN_UNKNOWN = -(2**31)  #: `gain_mdb` of a camera that does not say

#: magic, version, slot, barcode, frame, pulse, camera_ns, exposure_ns, width, height, arrived_ns, bits, pixel_format,
#: lines, lines_read, reserved, triggers, gain_mdb, reserved
_HEADER = struct.Struct("<4sHBBQQqIHHqBBHHHQiI")
HEADER_BYTES = _HEADER.size
assert HEADER_BYTES == 72


class FormatError(ValueError):
    """Not a record of this format, or one that says something the format forbids."""


class CutShort(FormatError):
    """The file ends inside a record. Every record before it was whole."""


class Barcode(IntEnum):
    LOW = 0
    HIGH = 1
    UNKNOWN = 2


class PixelFormat(IntEnum):
    """How a record's pixels are laid out (wl-xeyes' `docs/contracts/raw-video.md`, "Pixels")."""

    MONO8 = 0
    MONO10P = 1
    MONO12P = 2
    MONO16 = 3


#: Which `bits` each format holds.
FITS = {PixelFormat.MONO8: (8,), PixelFormat.MONO10P: (10,), PixelFormat.MONO12P: (12,),
        PixelFormat.MONO16: (10, 12, 16)}


def pixel_bytes(width: int, height: int, pixel_format: PixelFormat) -> int:
    """How many bytes the pixels of an image take."""
    count = width * height
    if pixel_format == PixelFormat.MONO10P:
        return (count * 10 + 7) // 8
    if pixel_format == PixelFormat.MONO12P:
        return (count * 12 + 7) // 8
    return 2 * count if pixel_format == PixelFormat.MONO16 else count


@dataclass(frozen=True, slots=True)
class Record:
    slot: int
    barcode: Barcode
    frame: int
    pulse: int
    camera_ns: int
    exposure_ns: int
    width: int
    height: int
    arrived_ns: int
    pixels: bytes  #: as `pixel_format` lays them out, row by row from the top; of 8 bits, a uint8 image's `tobytes()`
    bits: int = 8
    pixel_format: PixelFormat = PixelFormat.MONO8
    lines: int = 0  #: each input line's state as the image was exposed, line k in bit k
    lines_read: int = 0  #: which lines the camera read
    triggers: int = TRIGGERS_UNKNOWN
    gain_mdb: int = GAIN_UNKNOWN

    def image(self) -> np.ndarray:
        """The pixels as a height x width uint8 image. Only of `mono8`: the behavior cameras' images are 8 bits."""
        if self.pixel_format != PixelFormat.MONO8:
            raise FormatError(f"an image of {self.pixel_format.name.lower()}, not mono8")
        return np.frombuffer(self.pixels, np.uint8, self.width * self.height).reshape(self.height, self.width)


def _fields(slot, barcode, width, height, bits, pixel_format) -> None:
    """The rules every record keeps, written or read."""
    if slot >= SLOTS:
        raise FormatError(f"slot {slot}: the rig's slots are 0 to {SLOTS - 1}")
    if barcode not in (0, 1, 2):
        raise FormatError(f"barcode {barcode}: 0 low, 1 high or 2 unknown")
    if not width or not height:
        raise FormatError(f"an image of {width} x {height}")
    if pixel_format not in iter(PixelFormat):
        raise FormatError(f"pixel format {pixel_format}: 0 to 3")
    if bits not in FITS[PixelFormat(pixel_format)]:
        raise FormatError(f"{bits} bits a pixel in {PixelFormat(pixel_format).name.lower()}")


def pack(record: Record) -> bytes:
    """The record's bytes. Raises `FormatError` if the format forbids it."""
    r = record
    _fields(r.slot, r.barcode, r.width, r.height, r.bits, r.pixel_format)
    try:
        header = _HEADER.pack(MAGIC, VERSION, r.slot, r.barcode, r.frame, r.pulse, r.camera_ns, r.exposure_ns, r.width,
                              r.height, r.arrived_ns, r.bits, r.pixel_format, r.lines, r.lines_read, 0, r.triggers,
                              r.gain_mdb, 0)
    except struct.error as e:
        raise FormatError(f"a value does not fit its field: {e}") from e
    data = header + bytes(r.pixels)
    unpack(data)  # one set of rules, applied to what is really written
    return data


def _header(data: bytes) -> dict:
    """The fields before the pixels, by name. `data` holds at least the header."""
    (magic, version, slot, barcode, frame, pulse, camera_ns, exposure_ns, width, height, arrived_ns, bits, pixel_format,
     lines, lines_read, _, triggers, gain_mdb, _) = _HEADER.unpack_from(data)
    if magic != MAGIC:
        raise FormatError(f"starts with {magic!r}, not XSFR")
    if version != VERSION:
        raise FormatError(f"format version {version}, not 1")
    _fields(slot, barcode, width, height, bits, pixel_format)
    return dict(slot=slot, barcode=Barcode(barcode), frame=frame, pulse=pulse, camera_ns=camera_ns,
                exposure_ns=exposure_ns, width=width, height=height, arrived_ns=arrived_ns, bits=bits,
                pixel_format=PixelFormat(pixel_format), lines=lines, lines_read=lines_read, triggers=triggers,
                gain_mdb=gain_mdb)


def unpack(data: bytes) -> Record:
    """The record in `data`. Raises `FormatError`, and nothing else, if it is not exactly one."""
    if len(data) < HEADER_BYTES:
        raise FormatError(f"{len(data)} bytes: shorter than a header")
    fields = _header(data)
    pixels = bytes(data[HEADER_BYTES:])
    wanted = pixel_bytes(fields["width"], fields["height"], fields["pixel_format"])
    if len(pixels) != wanted:
        raise FormatError(f"{len(pixels)} bytes of pixels, not the {wanted} of {fields['width']} x {fields['height']} "
                          f"in {fields['pixel_format'].name.lower()}")
    return Record(**fields, pixels=pixels)


def _same_camera(first: Record, record: Record) -> None:
    """A file is one camera's: one slot, one size, one pixel format."""
    if record.slot != first.slot:
        raise FormatError(f"a record of slot {record.slot} in a file of slot {first.slot}")
    if (record.width, record.height) != (first.width, first.height):
        raise FormatError(f"a record of {record.width} x {record.height} in a file of {first.width} x {first.height}")
    if (record.pixel_format, record.bits) != (first.pixel_format, first.bits):
        raise FormatError(f"a record of {record.bits} bits in {record.pixel_format.name.lower()} in a file of "
                          f"{first.bits} bits in {first.pixel_format.name.lower()}")


def write(path: str | Path, slot: int, records: Iterable[Record]) -> int:
    """Write one camera's file of `records`, in their order, over any file there. Every record is of `slot`, and of the
    first's size and pixel format, or `FormatError` is raised. Returns how many."""
    first = None
    count = 0
    with open(path, "wb") as file:
        for record in records:
            if record.slot != slot:
                raise FormatError(f"a record of slot {record.slot} in a file of slot {slot}")
            first = first or record
            _same_camera(first, record)
            file.write(pack(record))
            count += 1
    return count


def read(path: str | Path) -> Iterator[Record]:
    """Each record of a file, in order. A cut file gives its whole records and then raises `CutShort`; a record of
    another slot, size or format than the first raises `FormatError`."""
    first = None
    with open(path, "rb") as file:
        while start := file.read(HEADER_BYTES):
            if len(start) < HEADER_BYTES:
                raise CutShort(f"{path}: cut short, {len(start)} bytes into a record")
            fields = _header(start)
            wanted = pixel_bytes(fields["width"], fields["height"], fields["pixel_format"])
            pixels = file.read(wanted)
            if len(pixels) < wanted:
                raise CutShort(f"{path}: cut short, {HEADER_BYTES + len(pixels)} bytes into a record")
            record = Record(**fields, pixels=pixels)
            first = first or record
            _same_camera(first, record)
            yield record
