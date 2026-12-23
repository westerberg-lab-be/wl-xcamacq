"""The signals message (`docs/contracts/signals-message.md`): the Python side, and the golden bytes.

C++ reads and repacks the same golden files in `tests/cpp/message_test.cpp`, so each language is held to the other's
bytes through them.
"""

from __future__ import annotations

import dataclasses
import math
import re
import struct
import zlib
from pathlib import Path

import numpy as np
import pytest

import make_golden as golden
from wl_xspectator import message as m

ROOT = Path(__file__).resolve().parent.parent
CONTRACT = ROOT / "docs" / "contracts" / "signals-message.md"
FOLDER = ROOT / "tests" / "golden" / "message-v1"

NAN = float("nan")
TABLE = golden.example_table()
TABLE_ID = m.table_id(TABLE)
PULSES = m.Header(m.Kind.PULSES, golden.RUN, TABLE_ID, golden.SENT_NS, 100, m.HEADER_RIG_CLOCK)
TABLE_HEADER = dataclasses.replace(PULSES, kind=m.Kind.TABLE)


def _bytes(name: str) -> bytes:
    return (FOLDER / f"{name}.bin").read_bytes()


def _tables() -> dict[int, m.Table]:
    tables = {}
    for path in sorted(FOLDER.glob("*.bin")):
        if path.read_bytes()[6] == m.Kind.TABLE:
            message = m.unpack(path.read_bytes(), {})
            tables[message.header.table_id] = message.table
    return tables


def _record(set_: int, **change) -> m.Record:
    return golden.record(TABLE, set_, **change)


def _pulses(*records: m.Record, header: m.Header = PULSES) -> bytes:
    return m.pack_pulses(header, TABLE, records)


# ---- The golden files -----------------------------------------------------------------------------------------


def test_golden_files_are_the_codes_own():
    assert golden.check() == []
    assert len(_bytes("largest")) <= m.MAX_BYTES
    assert len(_bytes("largest_table")) <= m.MAX_BYTES
    largest = m.unpack(_bytes("largest_table"), {}).table  # every limit at once
    assert [len(c.keypoints) for c in largest.cameras] == [m.MAX_KEYPOINTS] * m.SLOTS
    assert [len(p.points) for p in largest.pairs] == [m.MAX_POINTS] * m.MAX_PAIRS
    assert (len(largest.signals), len(largest.sound)) == (m.MAX_SIGNALS, m.MAX_SOUND)
    names = [n for c in largest.cameras for n in (c.role, *c.keypoints)] + [n for p in largest.pairs for n in (
        p.name, *p.points)] + list(largest.signals) + list(largest.sound)
    assert {len(n.encode()) for n in names} == {m.MAX_NAME_BYTES}
    assert {len(c.model.encode()) for c in largest.cameras} == {m.MAX_MODEL_BYTES}
    assert m.unpack(_bytes("largest"), {m.table_id(largest): largest}).header.table_id == m.table_id(largest)


def test_python_and_cpp_read_each_others_bytes():
    """Python's half: every golden file read and packed again is the same bytes. C++'s half is
    `MessageGolden.PythonAndCppReadEachOthersBytes`."""
    tables = _tables()
    names = sorted(p.stem for p in FOLDER.glob("*.bin"))
    assert set(names) >= {"table_example", "one_set", "two_sets", "camera_lost", "each_why", "clock_unknown",
                          "skipped_saturated", "largest"}
    for name in names:
        data = _bytes(name)
        message = m.unpack(data, tables)
        if message.header.kind == m.Kind.TABLE:
            assert m.pack_table(message.header, message.table) == data, name
        else:
            assert m.pack_pulses(message.header, message.table, message.records) == data, name


def test_a_table_whose_crc_is_zero_has_id_one():
    data = _bytes("table_crc_zero")
    assert zlib.crc32(data[m.HEADER_BYTES:]) == 0
    assert struct.unpack_from("<I", data, 12)[0] == 1
    assert m.table_id(m.unpack(data, {}).table) == 1
    with pytest.raises(m.FormatError, match="table id 0"):
        m.unpack(data[:12] + bytes(4) + data[16:], {})


def test_json_escapes_are_canonical():
    body = _bytes("table_escapes")[m.HEADER_BYTES:]
    assert body.isascii() and b"\\u00e9" in body and b"\\ud83d\\ude00" in body and b'\\"' in body
    table = m.unpack(_bytes("table_escapes"), {}).table
    assert table.cameras[0].keypoints[3] == "smile \U0001F600"
    # The same table with a space after a comma, or with "é" in upper case, is another table's bytes.
    for other in (body.replace(b",", b", ", 1), body.replace(b"\\u00e9", b"\\u00E9", 1)):
        data = struct.pack("<4sHBBIIqHHI", m.MAGIC, 1, 1, 0, 1, zlib.crc32(other) or 1, 0, 0, 0, len(other)) + other
        with pytest.raises(m.FormatError, match="canonical"):
            m.unpack(data, {})


# ---- Each field at its offset ---------------------------------------------------------------------------------


_SIZES = {"4 bytes": 4, "u8": 1, "u16": 2, "u32": 4, "i64": 8, "u64": 8, "4 × u8": 4}
_FORMATS = {"u8": "<B", "u16": "<H", "u32": "<I", "i64": "<q", "u64": "<Q"}


def _documented(heading: str) -> dict[str, tuple[int, str]]:
    """The table under `## <heading>` in the contract: field -> (offset, type)."""
    text = CONTRACT.read_text(encoding="utf-8")
    section = text.split(f"## {heading}\n", 1)[1].split("\n## ", 1)[0]
    rows = re.findall(r"^\| (\d+) \| `(\w+)` \| ([^|]+?) \|", section, re.M)
    assert rows, heading
    return {field: (int(offset), kind) for offset, field, kind in rows}


def _changed(a: bytes, b: bytes) -> set[int]:
    assert len(a) == len(b)
    return {i for i in range(len(a)) if a[i] != b[i]}


def other_than_nan(data: bytes, at: int) -> list[float]:
    x, y, likelihood = struct.unpack_from("<3f", data, at)
    return [] if math.isnan(x) and math.isnan(y) and likelihood == 0.0 else [x, y, likelihood]


def test_each_field_sits_at_its_documented_offset():
    header, fixed = _documented("The header"), _documented("A pulse record")
    assert sum(_SIZES[t] for _, t in header.values()) == m.HEADER_BYTES
    assert sum(_SIZES[t] for _, t in fixed.values()) == m.RECORD_FIXED_BYTES
    for table in (header, fixed):  # no gap, no overlap
        spans = sorted((o, o + _SIZES[t]) for o, t in table.values())
        assert all(a[1] == b[0] for a, b in zip(spans, spans[1:])) and spans[0][0] == 0

    older = _record(40, status=(0, 0, m.Status.LAMP_WRONG, m.Status.NO_MODEL))
    newer = _record(41, status=(0, 0, m.Status.LAMP_WRONG, m.Status.NO_MODEL))
    base = _pulses(newer, older)
    size = m.record_bytes(TABLE)

    # The header: what is not set by the caller is read where the table says.
    read = {f: (base[o:o + 4] if t == "4 bytes" else struct.unpack_from(_FORMATS[t], base, o)[0])
            for f, (o, t) in header.items()}
    assert read == {"magic": b"XSSG", "version": 1, "kind": 2, "records": 2, "run": golden.RUN,
                    "table_id": TABLE_ID, "sent_ns": golden.SENT_NS, "rate_hz": 100, "flags": 1,
                    "bytes": 2 * size}
    for field, value in (("run", 7), ("sent_ns", -5), ("rate_hz", 500), ("flags", 0)):
        other = _pulses(newer, older, header=dataclasses.replace(PULSES, **{field: value}))
        offset, kind = header[field]
        assert _changed(base, other) <= set(range(offset, offset + _SIZES[kind])), field
        assert struct.unpack_from(_FORMATS[kind], other, offset)[0] == value, field

    # The record's fixed part, in both records.
    changes = {"set": 45, "mid_rig_ns": -77, "rig_error_ns": 9, "lab_error_ns": 11, "mid_lab_ns": 123, "skipped": 3,
               "flags": m.RECORD_SOUND_BY_ARRIVAL, "present": newer.present & ~0b0100,
               "status": (0, 0, m.Status.NO_MODEL, m.Status.LAMP_WRONG)}
    assert set(changes) == set(fixed)
    for index, start in ((0, m.HEADER_BYTES), (1, m.HEADER_BYTES + size)):
        for field, value in changes.items():
            if index == 1 and field == "set":
                value = 39
            pair = [newer, older]
            pair[index] = dataclasses.replace(pair[index], **{field: value})
            other = _pulses(*pair)
            offset, kind = fixed[field]
            assert _changed(base, other) <= set(range(start + offset, start + offset + _SIZES[kind])), field
            got = other[start + offset:start + offset + 4] if field == "status" else struct.unpack_from(
                _FORMATS[kind], other, start + offset)[0]
            assert got == (bytes(value) if field == "status" else value), field

    # The parts after it, at 40 + 12ΣK + 12ΣP + 4S + 4F, in table order.
    at = m.HEADER_BYTES + m.RECORD_FIXED_BYTES
    for slot, camera in enumerate(TABLE.cameras):
        for j in range(len(camera.keypoints)):
            if newer.status[slot] != m.Status.MEASURED:  # NaN, NaN, 0 and nothing else
                assert other_than_nan(base, at) == [], (slot, j)
            for v in range(3) if newer.status[slot] == m.Status.MEASURED else ():
                points = [list(p) for p in newer.keypoints[slot]]
                points[j][v] = 0.125
                keypoints = list(newer.keypoints)
                keypoints[slot] = tuple(map(tuple, points))
                other = _pulses(dataclasses.replace(newer, keypoints=tuple(keypoints)), older)
                assert _changed(base, other) <= set(range(at + 4 * v, at + 4 * v + 4)), (slot, j, v)
                assert struct.unpack_from("<f", other, at + 4 * v)[0] == 0.125
            at += 12
    at += 12 * sum(len(p.points) for p in TABLE.pairs)
    for i in range(len(TABLE.signals)):
        signals = list(newer.signals)
        signals[i] = dataclasses.replace(signals[i], changes=999)
        other = _pulses(dataclasses.replace(newer, signals=tuple(signals)), older)
        assert _changed(base, other) <= {at + 2, at + 3} and struct.unpack_from("<H", other, at + 2)[0] == 999
        signals = list(newer.signals)
        signals[i] = m.SignalState(m.State.NOT_MEASURED, m.Why.LIKELIHOOD, newer.signals[i].changes)
        other = _pulses(dataclasses.replace(newer, signals=tuple(signals)), older)
        assert _changed(base, other) <= {at, at + 1} and other[at:at + 2] == bytes([2, 7])
        at += 4
    for i in range(len(TABLE.sound)):
        sound = list(newer.sound)
        sound[i] = 7.75
        other = _pulses(dataclasses.replace(newer, sound=tuple(sound)), older)
        assert _changed(base, other) <= set(range(at, at + 4)), i
        assert struct.unpack_from("<f", other, at)[0] == 7.75
        at += 4
    assert at == m.HEADER_BYTES + size


# ---- The rules ------------------------------------------------------------------------------------------------


def _with_signal(state: int, why: int) -> m.Record:
    record = _record(5)
    signals = list(record.signals)
    signals[3] = m.SignalState(state, why, 0)
    return dataclasses.replace(record, signals=tuple(signals))


def _signal_bytes(state: int, why: int) -> bytes:
    """A good message with signal 3's state and why written in, past the packer."""
    data = bytearray(_pulses(_record(5)))
    at = m.HEADER_BYTES + m.RECORD_FIXED_BYTES + 12 * sum(len(c.keypoints) for c in TABLE.cameras) + 4 * 3
    data[at:at + 2] = bytes([state, why])
    return bytes(data)


def test_not_measured_carries_its_reason():
    for why in m.Why:
        expected_state = m.State.NOT_MEASURED if why else m.State.ON
        _pulses(_with_signal(expected_state, why))  # the good ones pack
    for state, why in ((m.State.NOT_MEASURED, m.Why.NONE), (m.State.OFF, m.Why.CAMERA), (m.State.ON, m.Why.LIKELIHOOD),
                       (m.State.ON, m.Why.NOT_SET)):
        with pytest.raises(m.FormatError, match="not measured always says why"):
            _pulses(_with_signal(state, why))
        with pytest.raises(m.FormatError, match="not measured always says why"):
            m.unpack(_signal_bytes(state, why), {TABLE_ID: TABLE})
    for state, why in ((3, 1), (2, 8)):
        with pytest.raises(m.FormatError, match="signal"):
            m.unpack(_signal_bytes(state, why), {TABLE_ID: TABLE})


def test_a_lost_camera_cannot_carry_a_keypoint():
    lost = (0, 0, m.Status.CAMERA_LOST, 0)
    good = _record(7, status=lost)
    m.unpack(_pulses(good), {TABLE_ID: TABLE})
    for value in ((12.0, NAN, 0.0), (NAN, 3.0, 0.0), (NAN, NAN, 0.5)):
        keypoints = list(good.keypoints)
        keypoints[2] = (value,) + keypoints[2][1:]
        with pytest.raises(m.FormatError, match="not measured but carries a keypoint"):
            _pulses(dataclasses.replace(good, keypoints=tuple(keypoints)))
    # Written past the packer: slot 2's first x made finite.
    data = bytearray(_pulses(good))
    at = m.HEADER_BYTES + m.RECORD_FIXED_BYTES + 12 * 24
    data[at:at + 4] = struct.pack("<f", 12.0)
    with pytest.raises(m.FormatError, match="not measured but carries a keypoint"):
        m.unpack(bytes(data), {TABLE_ID: TABLE})
    # A measured slot needs its frame; a lost one may not have one.
    with pytest.raises(m.FormatError, match="frame being present"):
        _pulses(dataclasses.replace(good, present=good.present | 0b0100))
    with pytest.raises(m.FormatError, match="frame being present"):
        _pulses(dataclasses.replace(good, present=good.present & ~0b0001))


def test_names_and_limits_are_refused_beyond_the_contract():
    def table(**change) -> m.Table:
        return dataclasses.replace(TABLE, **change)

    m.table_id(table(signals=("x" * 16,)))
    for bad in (
        table(signals=("x" * 17,)),  # 17 bytes
        table(signals=("é" * 9,)),  # 18 bytes of UTF-8 in 9 characters
        table(signals=("",)),
        table(signals=("tab\there",)),
        table(signals=("a", "a")),
        table(signals=tuple(f"s{i}" for i in range(m.MAX_SIGNALS + 1))),
        table(sound=tuple(f"s{i}" for i in range(m.MAX_SOUND + 1))),
        table(cameras=(dataclasses.replace(TABLE.cameras[0], keypoints=tuple(f"k{i}" for i in range(49))),)
              + TABLE.cameras[1:]),
        table(cameras=(dataclasses.replace(TABLE.cameras[0], slot=1),) + TABLE.cameras[1:]),
        table(cameras=TABLE.cameras[:3]),
        table(cameras=(dataclasses.replace(TABLE.cameras[0], model=""),) + TABLE.cameras[1:]),
        table(cameras=(dataclasses.replace(TABLE.cameras[0], model="m" * 65),) + TABLE.cameras[1:]),
        table(cameras=(dataclasses.replace(TABLE.cameras[0], role="face_r"),) + TABLE.cameras[1:]),
        table(pairs=TABLE.pairs + (m.PairEntry("third", (0, 2), ()),)),
        table(pairs=(m.PairEntry("same", (1, 1), ()),)),
        table(pairs=(m.PairEntry("far", (0, 4), ()),)),
        # Every limit at once, but names that escape to six bytes a character: past 8160 bytes of JSON.
        dataclasses.replace(golden.largest_table(), signals=tuple(f"éè{i:04d}" + "à" * 4
                                                                  for i in range(m.MAX_SIGNALS))),
    ):
        with pytest.raises(m.FormatError):
            m.table_id(bad)


def test_an_unknown_table_raises_unknown_table():
    with pytest.raises(m.UnknownTable) as raised:
        m.unpack(_bytes("one_set"), {})
    assert raised.value.table_id == TABLE_ID and isinstance(raised.value, m.FormatError)
    # A header that names the wrong table is refused when packing.
    with pytest.raises(m.FormatError, match="table id"):
        m.pack_pulses(dataclasses.replace(PULSES, table_id=TABLE_ID ^ 1), TABLE, [_record(1)])


def test_damaged_messages_are_refused_never_misread():
    tables = _tables()
    data = _bytes("two_sets")
    size = m.record_bytes(TABLE)
    for length in range(len(data)):
        with pytest.raises(m.FormatError):
            m.unpack(data[:length], tables)

    def patched(offset: int, fmt: str, value: int) -> bytes:
        out = bytearray(data)
        struct.pack_into(fmt, out, offset, value)
        return bytes(out)

    damaged = {
        "magic": b"XSSH" + data[4:],
        "version 2": patched(4, "<H", 2),
        "kind 3": patched(6, "<B", 3),
        "0 records": patched(7, "<B", 0),
        "3 records": patched(7, "<B", 3),
        "1 record, 2 records' bytes": patched(7, "<B", 1),
        "a byte count too large": patched(28, "<I", len(data) - m.HEADER_BYTES + 1),
        "a byte count too small": patched(28, "<I", len(data) - m.HEADER_BYTES - 1),
        "a byte more than counted": data + b"\0",
        "header flag bit 1": patched(26, "<H", 3),
        "records oldest first": data[:32] + data[32 + size:] + data[32:32 + size],
        "a table id 0": patched(12, "<I", 0),
        "over 8192 bytes": data + bytes(m.MAX_BYTES),
    }
    refused = []
    for what, bad in damaged.items():
        try:
            m.unpack(bad, tables)
        except m.FormatError:
            refused.append(what)
    assert refused == list(damaged)
    table = _bytes("table_example")
    for bad in (table[:-1], table[:-1] + b" ", table[:40] + b"X" + table[41:]):
        with pytest.raises(m.FormatError):
            m.unpack(bad, tables)

    # 10,000 random buffers: golden files with bytes changed, cut or lengthened, and noise behind a good header.
    rng = np.random.default_rng(1)
    sources = [p.read_bytes() for p in sorted(FOLDER.glob("*.bin"))]
    accepted = 0
    for _ in range(10_000):
        source = bytearray(sources[rng.integers(len(sources))])
        choice = rng.integers(4)
        if choice == 0:
            for _ in range(rng.integers(1, 4)):
                source[rng.integers(len(source))] = rng.integers(256)
        elif choice == 1:
            source = source[: rng.integers(len(source) + 1)]
        elif choice == 2:
            source = source[:32] + bytearray(rng.integers(0, 256, rng.integers(0, 2000), dtype=np.uint8).tobytes())
        else:
            source = bytearray(rng.integers(0, 256, rng.integers(0, 9000), dtype=np.uint8).tobytes())
        try:
            m.unpack(bytes(source), tables)
            accepted += 1
        except m.FormatError:
            pass
    assert 0 < accepted < 10_000  # some changes are to times and counts, which any value may hold


# ---- The reader -----------------------------------------------------------------------------------------------


def _stream(sets: int, run: int = golden.RUN) -> list[bytes]:
    """The table, then one pulses message for each set, each carrying the set before it as well."""
    header = dataclasses.replace(PULSES, run=run)
    out = [m.pack_table(dataclasses.replace(TABLE_HEADER, run=run), TABLE)]
    for s in range(sets):
        out.append(m.pack_pulses(header, TABLE, [_record(s)] if s == 0 else [_record(s), _record(s - 1)]))
    return out


def test_a_dropped_message_costs_nothing():
    stream = _stream(1000)
    table, pulses = stream[0], stream[1:]
    # Every other pulses message dropped, from the second on; the sender's final message, after set 999, comes.
    reader = m.Reader()
    given = [r.set for data in [table] + pulses[0::2] + [pulses[-1]] for r in reader.accept(data)]
    assert given == list(range(1000)) and reader.lost == 0
    # Two in a row dropped: the set the first carried alone is lost.
    reader = m.Reader()
    given = [r.set for data in [table] + pulses[:500] + pulses[502:] for r in reader.accept(data)]
    assert given == [s for s in range(1000) if s != 500] and reader.lost == 1
    # Sets the sender says it skipped are not lost.
    reader = m.Reader()
    reader.accept(table)
    reader.accept(_pulses(_record(10)))
    assert [r.set for r in reader.accept(_pulses(_record(14, skipped=3)))] == [14] and reader.lost == 0
    assert [r.set for r in reader.accept(_pulses(_record(20, skipped=2)))] == [20] and reader.lost == 3


def test_a_new_run_number_starts_over():
    reader = m.Reader()
    first, second = _stream(50, run=1), _stream(5, run=2)
    assert [r.set for d in first for r in reader.accept(d)] == list(range(50))
    assert [r.set for d in second for r in reader.accept(d)] == list(range(5))
    assert reader.restarts == 1 and reader.lost == 0
    assert reader.accept(first[-1]) == []  # late, from the run before
    assert [r.set for r in reader.accept(_stream(6, run=2)[-1])] == [5]


def test_a_new_table_is_never_read_with_the_old():
    """A model change mid-session: the new rows must not be laid over the old keypoint names."""
    new_table = dataclasses.replace(TABLE, cameras=(dataclasses.replace(TABLE.cameras[0], model="fixture@2",
                                                                        keypoints=TABLE.cameras[0].keypoints[:11]),)
                                    + TABLE.cameras[1:])
    new_id = m.table_id(new_table)
    assert new_id != TABLE_ID and m.record_bytes(new_table) == m.record_bytes(TABLE) - 12
    header = dataclasses.replace(PULSES, table_id=new_id)

    def new(s: int) -> bytes:
        return m.pack_pulses(header, new_table, [golden.record(new_table, s), golden.record(new_table, s - 1)])

    reader = m.Reader()
    assert [r.set for d in _stream(10) for r in reader.accept(d)] == list(range(10))
    for s in range(10, 13):  # the new table's message was lost
        assert reader.accept(new(s)) == []
    assert reader.unknown_table == 3  # 9 is the old table's, and was given; 10, 11, 12 are counted once each
    with pytest.raises(m.UnknownTable):
        m.unpack(new(12), {TABLE_ID: TABLE})
    reader.accept(m.pack_table(dataclasses.replace(TABLE_HEADER, table_id=new_id), new_table))
    given = reader.accept(new(13))
    assert [r.set for r in given] == [13] and reader.unknown_table == 3 and reader.lost == 0
    assert len(given[0].keypoints[0]) == 11 and math.isfinite(given[0].keypoints[0][10][0])
    # And the old table's pulses are still read by the old table.
    assert reader.accept(_pulses(_record(15), _record(14)))[0].keypoints[0] == _record(14).keypoints[0]


def test_a_refused_message_changes_nothing_in_the_reader():
    reader = m.Reader()
    for d in _stream(3):
        reader.accept(d)
    before = (reader.lost, reader.restarts, reader.unknown_table, reader._set, reader._run)
    with pytest.raises(m.FormatError):
        reader.accept(_bytes("two_sets")[:-1])
    with pytest.raises(m.FormatError):
        reader.accept(_signal_bytes(m.State.NOT_MEASURED, m.Why.NONE))
    assert (reader.lost, reader.restarts, reader.unknown_table, reader._set, reader._run) == before
