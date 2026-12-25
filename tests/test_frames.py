"""One frame's record, `XSFR` (`docs/contracts/frame-record.md`): the Python side, the golden bytes, and footage.

The C++ halves of the shared tests come with the plan's Task 3b (`tests/cpp/frame_test.cpp`, and `FootageCamera` in
`test_footage_round_trip`), which reads the same golden files.
"""

from __future__ import annotations

import dataclasses
import json
import re
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

import make_golden_frames as golden
from wl_xspectator import frames

ROOT = Path(__file__).resolve().parent.parent
FOLDER = ROOT / "tests" / "golden" / "frame-v1"
CONTRACT = ROOT / "docs" / "contracts" / "frame-record.md"
SMALL = ROOT / "tests" / "fixtures" / "cameras" / "small.toml"

_SIZES = {"4 bytes": 4, "u8": 1, "u16": 2, "u32": 4, "i32": 4, "i64": 8, "u64": 8}
_FORMATS = {"u8": "<B", "u16": "<H", "u32": "<I", "i32": "<i", "i64": "<q", "u64": "<Q"}


def _record(**changes) -> frames.Record:
    base = frames.Record(slot=1, barcode=frames.Barcode.HIGH, frame=41, pulse=40, camera_ns=410_000_000,
                         exposure_ns=2_000_000, width=4, height=3, arrived_ns=123, pixels=bytes(range(12)),
                         lines=0b100, lines_read=0b100, triggers=40, gain_mdb=-1500)
    return dataclasses.replace(base, **changes)


# The golden files ------------------------------------------------------------------------------------------------------


def test_golden_files_are_the_codes_own():
    assert golden.check() == []


def test_the_golden_frames_read_in_both_languages():
    """Python's half: the three golden frames read as their JSON says, and packed again are the same bytes; slot 5 is
    refused. C++'s half is the plan's Task 3b (`tests/cpp/frame_test.cpp`)."""
    data = (FOLDER / "three_frames.bin").read_bytes()
    described = json.loads((FOLDER / "three_frames.json").read_text())["records"]
    read = list(frames.read(FOLDER / "three_frames.bin"))
    assert len(read) == len(described) == 3
    for k, (record, fields) in enumerate(zip(read, described)):
        assert (record.width, record.height) == (192, 120)
        for name, value in fields.items():
            if name != "pixels":
                assert getattr(record, name) == value, (k, name)
        assert record.image().tolist() == golden.image(k).tolist()
    assert b"".join(frames.pack(r) for r in read) == data
    with pytest.raises(frames.FormatError, match="slot 5"):
        frames.unpack((FOLDER / "slot_five.bin").read_bytes())
    assert (FOLDER / "slot_five.bin").read_bytes()[6] == 5


# The layout ------------------------------------------------------------------------------------------------------------


def _documented() -> dict[str, tuple[int, str]]:
    """The table under `## The record` in the contract: field -> (offset, type)."""
    section = CONTRACT.read_text(encoding="utf-8").split("## The record\n", 1)[1].split("\n## ", 1)[0]
    rows = re.findall(r"^\| (\d+) \| ([^|]+?) \| `(\w+)` \|", section, re.M)
    assert rows
    return {field: (int(offset), kind) for offset, kind, field in rows}


def test_each_field_sits_at_its_documented_offset():
    table = _documented()
    spans = sorted((o, o + _SIZES[t]) for o, t in table.values())
    assert spans[0][0] == 0 and all(a[1] == b[0] for a, b in zip(spans, spans[1:]))
    assert spans[-1][1] == frames.HEADER_BYTES == 72

    base = frames.pack(_record())
    read = {f: (base[o:o + 4] if t == "4 bytes" else struct.unpack_from(_FORMATS[t], base, o)[0])
            for f, (o, t) in table.items()}
    assert read == {"magic": b"XSFR", "version": 1, "slot": 1, "barcode": 1, "frame": 41, "pulse": 40,
                    "camera_ns": 410_000_000, "exposure_ns": 2_000_000, "width": 4, "height": 3, "arrived_ns": 123,
                    "bits": 8, "pixel_format": 0, "lines": 4, "lines_read": 4, "reserved_54": 0, "triggers": 40,
                    "gain_mdb": -1500, "reserved_68": 0}
    changes = {"slot": 4, "barcode": frames.Barcode.UNKNOWN, "frame": 2**64 - 2, "pulse": 7, "camera_ns": -5,
               "exposure_ns": 9, "arrived_ns": -1, "lines": 0xFFFF, "lines_read": 1, "triggers": frames.TRIGGERS_UNKNOWN,
               "gain_mdb": frames.GAIN_UNKNOWN}
    for field, value in changes.items():
        other = frames.pack(_record(**{field: value}))
        offset, kind = table[field]
        changed = {i for i in range(len(base)) if base[i] != other[i]}
        assert changed and changed <= set(range(offset, offset + _SIZES[kind])), field
        assert struct.unpack_from(_FORMATS[kind], other, offset)[0] == value, field
    assert base[frames.HEADER_BYTES:] == bytes(range(12))


def test_reserved_bytes_are_written_zero_and_not_looked_at():
    data = bytearray(frames.pack(_record()))
    data[54:56] = b"\x01\x02"
    data[68:72] = b"\xff\xff\xff\xff"
    assert frames.unpack(bytes(data)) == _record()


@pytest.mark.parametrize(("at", "value", "says"), [
    (0, b"XIMG", "XSFR"), (4, struct.pack("<H", 2), "version 2"), (6, b"\x05", "slot 5"), (7, b"\x03", "barcode 3"),
    (36, b"\x00\x00", "0 x 3"), (38, b"\x00\x00", "4 x 0"), (48, b"\x0a", "10 bits"), (49, b"\x04", "pixel format 4"),
])
def test_what_the_format_forbids_is_refused(at, value, says):
    data = bytearray(frames.pack(_record()))
    data[at:at + len(value)] = value
    with pytest.raises(frames.FormatError, match=re.escape(says)):
        frames.unpack(bytes(data))


def test_a_record_that_breaks_the_format_is_never_written():
    for bad in (dict(slot=5), dict(barcode=3), dict(width=0), dict(bits=10), dict(pixels=bytes(11)),
                dict(frame=-1), dict(gain_mdb=2**31)):
        with pytest.raises(frames.FormatError):
            frames.pack(_record(**bad))


def test_pixels_of_the_wrong_length_are_refused():
    data = frames.pack(_record())
    for wrong in (data[:-1], data + b"\x00"):
        with pytest.raises(frames.FormatError, match="bytes of pixels"):
            frames.unpack(wrong)


def test_each_pixel_format_takes_its_bytes():
    assert [frames.pixel_bytes(5, 3, f) for f in frames.PixelFormat] == [15, 19, 23, 30]
    deep = _record(bits=12, pixel_format=frames.PixelFormat.MONO12P, pixels=bytes(18))
    assert frames.unpack(frames.pack(deep)) == deep
    with pytest.raises(frames.FormatError, match="mono8"):
        deep.image()


# A file ----------------------------------------------------------------------------------------------------------------


def test_a_file_is_one_cameras_records(tmp_path):
    path = tmp_path / "slot1.xsfr"
    records = [_record(frame=k, pixels=bytes([k]) * 12) for k in range(5)]
    assert frames.write(path, 1, records) == 5
    assert list(frames.read(path)) == records
    assert path.stat().st_size == 5 * (72 + 12)


@pytest.mark.parametrize(("other", "says"), [
    (dict(slot=2), "slot 2"), (dict(width=3, height=4), "3 x 4"),
    (dict(bits=16, pixel_format=frames.PixelFormat.MONO16, pixels=bytes(24)), "mono16"),
])
def test_a_file_holds_one_slot_one_size_and_one_format(tmp_path, other, says):
    path = tmp_path / "mixed.xsfr"
    with pytest.raises(frames.FormatError, match=re.escape(says)):
        frames.write(path, 1, [_record(), _record(**other)])
    path.write_bytes(frames.pack(_record()) + frames.pack(_record(**other)))
    with pytest.raises(frames.FormatError, match=re.escape(says)):
        list(frames.read(path))


def test_a_cut_file_gives_its_whole_records_then_says_so(tmp_path):
    path = tmp_path / "cut.xsfr"
    whole = frames.pack(_record(frame=1)) + frames.pack(_record(frame=2))
    for cut in (3, 50, 72 + 5):
        path.write_bytes(whole + frames.pack(_record(frame=3))[:cut])
        got = []
        with pytest.raises(frames.CutShort):
            for record in frames.read(path):
                got.append(record.frame)
        assert got == [1, 2], cut


# Footage ---------------------------------------------------------------------------------------------------------------


def _pgm(path: Path, image: np.ndarray, maxval: int = 255) -> None:
    height, width = image.shape
    path.write_bytes(f"P5\n# a comment\n{width} {height}\n{maxval}\n".encode() + image.astype(np.uint8).tobytes())


def _make_footage(*args) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(ROOT / "tools" / "make_footage.py"), *map(str, args)],
                          capture_output=True, text=True, cwd=ROOT)


def test_footage_round_trip(tmp_path):
    """Python's half: PGMs at twice the small camera's size and half its rate, through `make_footage.py` and read back:
    the pixels as 2 x 2 means, each image held for two triggers, frame numbers counting, and `camera_ns` 10,000,000 ns
    apart at 100/s. `FootageCamera`'s half is the plan's Task 3b."""
    rng = np.random.default_rng(5)
    source = tmp_path / "pgm"
    source.mkdir()
    images = [rng.integers(0, 256, (240, 384)) for _ in range(4)]
    for k, image in enumerate(images):
        _pgm(source / f"{k:04d}.pgm", image)
    (source / "notes.txt").write_text("not an image")
    out = tmp_path / "slot3.xsfr"
    done = _make_footage("--from", source, "--slot", 3, "--camera", SMALL, "--to", out, "--from-rate", 50)
    assert done.returncode == 0, done.stderr

    read = list(frames.read(out))
    assert [r.frame for r in read] == list(range(8))
    assert [r.camera_ns for r in read] == [k * 10_000_000 for k in range(8)]
    assert {(r.slot, r.width, r.height, r.bits, r.pixel_format, r.exposure_ns) for r in read} == {
        (3, 192, 120, 8, frames.PixelFormat.MONO8, 2_000_000)}
    assert {(r.barcode, r.lines_read, r.arrived_ns) for r in read} == {(frames.Barcode.UNKNOWN, 0, 0)}
    for k, record in enumerate(read):
        source_image = images[k // 2].astype(float)
        means = source_image.reshape(120, 2, 192, 2).mean(axis=(1, 3))
        assert record.image().tolist() == np.floor(means + 0.5).astype(np.uint8).tolist(), k


def test_footage_stops_where_asked_and_refuses_more_than_it_has(tmp_path):
    source = tmp_path / "pgm"
    source.mkdir()
    for k in range(10):
        _pgm(source / f"{k:02d}.pgm", np.full((120, 192), 10 * k))
    out = tmp_path / "out.xsfr"
    assert _make_footage("--from", source, "--slot", 0, "--camera", SMALL, "--to", out, "--seconds", 0.05).returncode == 0
    assert [r.image()[0, 0] for r in frames.read(out)] == [0, 10, 20, 30, 40]
    assert _make_footage("--from", source, "--slot", 0, "--camera", SMALL, "--to", out).returncode == 0
    assert len(list(frames.read(out))) == 10  # all of it at the camera's own rate, by default
    too_long = _make_footage("--from", source, "--slot", 0, "--camera", SMALL, "--to", out, "--seconds", 0.2)
    assert too_long.returncode != 0 and "0.1 s of footage" in too_long.stderr


def test_footage_of_another_shape_is_cropped_to_the_cameras_then_averaged(tmp_path):
    """A wider source loses its sides, whole pixels, centered: 200 x 120 at 192 x 120 keeps columns 4 to 195."""
    source = tmp_path / "pgm"
    source.mkdir()
    image = np.tile(np.arange(200) % 256, (120, 1))
    _pgm(source / "0.pgm", image)
    out = tmp_path / "out.xsfr"
    assert _make_footage("--from", source, "--slot", 0, "--camera", SMALL, "--to", out).returncode == 0
    (record,) = frames.read(out)
    assert record.image()[0].tolist() == list(range(4, 196))


@pytest.mark.parametrize(("header", "says"), [(b"P2\n2 2\n255\n", "not a binary PGM"),
                                              (b"P5\n2 2\n65535\n", "not 8 bits")])
def test_footage_that_is_not_an_8_bit_pgm_is_refused_by_name(tmp_path, header, says):
    source = tmp_path / "pgm"
    source.mkdir()
    (source / "bad.pgm").write_bytes(header + bytes(8))
    done = _make_footage("--from", source, "--slot", 0, "--camera", SMALL, "--to", tmp_path / "o.xsfr")
    assert done.returncode != 0 and "bad.pgm" in done.stderr and says in done.stderr


def test_footage_needs_images_and_a_slot_of_the_rig(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    done = _make_footage("--from", empty, "--slot", 0, "--camera", SMALL, "--to", tmp_path / "o.xsfr")
    assert done.returncode != 0 and "no .pgm" in done.stderr
    _pgm(empty / "0.pgm", np.zeros((120, 192)))
    done = _make_footage("--from", empty, "--slot", 5, "--camera", SMALL, "--to", tmp_path / "o.xsfr")
    assert done.returncode != 0 and "slot" in done.stderr
