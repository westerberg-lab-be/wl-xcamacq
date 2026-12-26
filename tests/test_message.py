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
FOLDER = ROOT / "tests" / "golden" / "message-v2"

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
    assert (len(largest.head.shape), len(largest.head.calibration)) == (m.MAX_MODEL_BYTES, m.MAX_NAME_BYTES)
    assert m.unpack(_bytes("largest"), {m.table_id(largest): largest}).header.table_id == m.table_id(largest)


def test_python_and_cpp_read_each_others_bytes():
    """Python's half: every golden file read and packed again is the same bytes. C++'s half is
    `MessageGolden.PythonAndCppReadEachOthersBytes`."""
    tables = _tables()
    names = sorted(p.stem for p in FOLDER.glob("*.bin"))
    assert set(names) >= {"table_example", "one_set", "two_sets", "camera_lost", "each_why", "clock_unknown",
                          "skipped_saturated", "no_head", "largest"}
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
        data = struct.pack("<4sHBBIIqHHI", m.MAGIC, m.VERSION, 1, 0, 1, zlib.crc32(other) or 1, 0, 0, 0, len(other)) + other
        with pytest.raises(m.FormatError, match="canonical"):
            m.unpack(data, {})


# ---- Each field at its offset ---------------------------------------------------------------------------------


_SIZES = {"4 bytes": 4, "u8": 1, "u16": 2, "u32": 4, "i64": 8, "u64": 8, "5 × u8": 5, "3 × u8": 3, "3 × f32": 12}
_FORMATS = {"u8": "<B", "u16": "<H", "u32": "<I", "i64": "<q", "u64": "<Q", "5 × u8": "<5B", "3 × u8": "<3B",
            "3 × f32": "<3f"}


def _documented(heading: str) -> dict[str, tuple[int, str]]:
    """The table under `## <heading>` in the contract: field -> (offset, type). A row of zero bytes is `zero_<offset>`."""
    text = CONTRACT.read_text(encoding="utf-8")
    section = text.split(f"## {heading}\n", 1)[1].split("\n## ", 1)[0]
    rows = re.findall(r"^\| (\d+) \| (`\w+`|zero) \| ([^|]+?) \|", section, re.M)
    assert rows, heading
    return {f"zero_{offset}" if field == "zero" else field.strip("`"): (int(offset), kind) for offset, field, kind in rows}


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

    status = (0, 0, m.Status.LAMP_WRONG, m.Status.NO_MODEL, 0)
    older, newer = _record(40, status=status), _record(41, status=status)
    base = _pulses(newer, older)
    size = m.record_bytes(TABLE)

    # The header: what is not set by the caller is read where the table says.
    read = {f: (base[o:o + 4] if t == "4 bytes" else struct.unpack_from(_FORMATS[t], base, o)[0])
            for f, (o, t) in header.items()}
    assert read == {"magic": b"XSSG", "version": 2, "kind": 2, "records": 2, "run": golden.RUN,
                    "table_id": TABLE_ID, "sent_ns": golden.SENT_NS, "rate_hz": 100, "flags": 1,
                    "bytes": 2 * size}
    for field, value in (("run", 7), ("sent_ns", -5), ("rate_hz", 500), ("flags", 0)):
        other = _pulses(newer, older, header=dataclasses.replace(PULSES, **{field: value}))
        offset, kind = header[field]
        assert _changed(base, other) <= set(range(offset, offset + _SIZES[kind])), field
        assert struct.unpack_from(_FORMATS[kind], other, offset)[0] == value, field

    # The record's fixed part, in both records.
    changes = {"set": 45, "mid_rig_ns": -77, "rig_error_ns": 9, "lab_error_ns": 11, "mid_lab_ns": 123, "skipped": 3,
               "flags": m.RECORD_SOUND_BY_ARRIVAL, "present": newer.present & ~0b00100,
               "status": (0, 0, m.Status.NO_MODEL, m.Status.LAMP_WRONG, 0),
               "head_flags": m.HEAD_PROVISIONAL, "head_cameras": 0b10000, "head_used": 7, "head_left_out": 3,
               "head_mm": (1.5, -2.25, 310.0), "head_mm_error": (2.5, 2.25, 4.0), "head_mm_fit": (1.25, 1.0, 3.0), "head_mm_noise": (0.75, 0.5, 1.0),
               "head_deg": (-30.5, 12.0, 0.125), "head_deg_error": (2.5, 2.0, 1.75), "head_deg_fit": (1.75, 1.6875, 0.5),
               "head_deg_noise": (0.5, 1.5625, 0.25)}
    zeros = {"zero_41", "zero_50"}
    assert set(changes) | zeros | {"head_state", "head_why"} == set(fixed)  # those two: the test after this one
    for index, start in ((0, m.HEADER_BYTES), (1, m.HEADER_BYTES + size)):
        for field, value in changes.items():
            if index == 1 and field == "set":
                value = 39
            pair = [newer, older]
            if field.startswith("head_"):
                pair[index] = dataclasses.replace(pair[index], head=dataclasses.replace(
                    pair[index].head, **{field.removeprefix("head_"): value}))
            else:
                pair[index] = dataclasses.replace(pair[index], **{field: value})
            other = _pulses(*pair)
            offset, kind = fixed[field]
            assert _changed(base, other) <= set(range(start + offset, start + offset + _SIZES[kind])), field
            assert _changed(base, other), field
            got = struct.unpack_from(_FORMATS[kind], other, start + offset)
            assert got == (value if isinstance(value, tuple) else (value,)), field
        for field in zeros:
            offset, kind = fixed[field]
            assert base[start + offset:start + offset + _SIZES[kind]] == bytes(_SIZES[kind]), field
            for byte in range(_SIZES[kind]):
                bad = bytearray(base)
                bad[start + offset + byte] = 1
                with pytest.raises(m.FormatError, match="zero byte"):
                    m.unpack(bytes(bad), {TABLE_ID: TABLE})

    # The parts after it, at 148 + 12ΣK + 12ΣP + 4S + 4F, in table order.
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
                       (m.State.ON, m.Why.NOT_SET), (m.State.OFF, m.Why.BLOCKED), (m.State.ON, m.Why.TOO_ROUGH)):
        with pytest.raises(m.FormatError, match="not measured always says why"):
            _pulses(_with_signal(state, why))
        with pytest.raises(m.FormatError, match="not measured always says why"):
            m.unpack(_signal_bytes(state, why), {TABLE_ID: TABLE})
    # 8 and 9 are the page message's own reasons: never in this message.
    for state, why in ((3, 1), (2, 8), (2, 9), (2, 12), (2, 255)):
        with pytest.raises(m.FormatError, match="signal"):
            m.unpack(_signal_bytes(state, why), {TABLE_ID: TABLE})


def test_the_numbers_of_the_statuses_and_reasons():
    assert {s.name: int(s) for s in m.Status} == {"MEASURED": 0, "NO_FRAME": 1, "CAMERA_LOST": 2, "LAMP_WRONG": 3,
                                                  "NO_MODEL": 4, "NOT_DUE": 5, "BLOCKED": 6}
    assert {w.name: int(w) for w in m.Why} == {"NONE": 0, "CAMERA": 1, "LAMP": 2, "MODEL": 3, "SOUND_INPUT": 4,
                                               "NOT_CALIBRATED": 5, "NOT_SET": 6, "LIKELIHOOD": 7, "BLOCKED": 10,
                                               "TOO_ROUGH": 11}


@pytest.mark.parametrize("status", [m.Status.NOT_DUE, m.Status.BLOCKED])
def test_a_slot_not_due_or_blocked_has_no_picture_and_no_keypoint(status):
    good = _record(7, status=(0, 0, status, 0, 0))
    assert good.present == 0b11011
    back = m.unpack(_pulses(good), {TABLE_ID: TABLE}).records[0]
    assert back.status[2] == status and len(back.keypoints[2]) == 12
    assert all(math.isnan(x) and math.isnan(y) and likelihood == 0.0 for x, y, likelihood in back.keypoints[2])
    for value in ((12.0, 3.0, 0.5), (NAN, NAN, 0.5)):
        keypoints = list(good.keypoints)
        keypoints[2] = keypoints[2][:-1] + (value,)
        with pytest.raises(m.FormatError, match="not measured but carries a keypoint"):
            _pulses(dataclasses.replace(good, keypoints=tuple(keypoints)))
    with pytest.raises(m.FormatError, match="frame being present"):
        _pulses(dataclasses.replace(good, present=0b11111))
    with pytest.raises(m.FormatError, match="status 7"):
        _pulses(dataclasses.replace(good, status=(0, 0, 7, 0, 0)))


# ---- The head ---------------------------------------------------------------------------------------------------


def _head_bytes(record: m.Record, field: str, *values, table: m.Table = TABLE) -> bytes:
    """A good message of `record` with one head field written over, past the packer."""
    offset, kind = _documented("A pulse record")[field]
    header = dataclasses.replace(PULSES, table_id=m.table_id(table))
    data = bytearray(m.pack_pulses(header, table, [record]))
    struct.pack_into(_FORMATS[kind], data, m.HEADER_BYTES + offset, *values)
    return bytes(data)


def test_a_head_is_read_as_it_was_packed():
    head = m.Head(m.State.ON - 1, m.Why.NONE, m.HEAD_PROVISIONAL, 0b10011, 21, 2, (1.0, -2.0, 3.0), (0.5, 0.5, 4.0),
                  (0.375, 0.5, 3.5), (0.25, 0.5, 3.0), (30.0, -10.0, 5.0), (2.0, 1.0, 1.5), (1.75, 1.0, 0.5), (1.5, 1.0, 0.25))
    back = m.unpack(_pulses(_record(5, head=head)), {TABLE_ID: TABLE}).records[0].head
    assert back == head
    # A record whose maker says nothing of the head says it is not measured, for no calibration, with no number.
    silent = m.Head()
    assert (silent.state, silent.why) == (m.State.NOT_MEASURED, m.Why.NOT_CALIBRATED)
    assert (silent.flags, silent.cameras, silent.used, silent.left_out) == (0, 0, 0, 0)
    assert all(math.isnan(v) for part in (silent.mm, silent.mm_error, silent.mm_fit, silent.mm_noise, silent.deg, silent.deg_error,
                                              silent.deg_fit, silent.deg_noise)
               for v in part)
    _pulses(_record(5, head=silent))


HEAD_NUMBERS = ("head_mm", "head_mm_error", "head_mm_fit", "head_mm_noise", "head_deg", "head_deg_error", "head_deg_fit", "head_deg_noise")


@pytest.mark.parametrize("part, whole", [("noise", "fit"), ("fit", "error")])
@pytest.mark.parametrize("of", ["mm", "deg"])
def test_the_noise_is_part_of_the_fits_error_and_that_of_the_total(of, part, whole):
    """noise <= fit <= total. So one taken for another is refused, wherever they differ."""
    good, field = _record(5), f"{of}_{part}"
    large, small = getattr(good.head, f"{of}_{whole}"), getattr(good.head, field)
    assert all(s < e for s, e in zip(small, large))
    m.unpack(_head_bytes(good, f"head_{field}", *large), {TABLE_ID: TABLE})  # it may be all of it
    for at in range(3):
        values = [s if k != at else e * 1.01 for k, (s, e) in enumerate(zip(small, large))]
        with pytest.raises(m.FormatError, match="more noise" if part == "noise" else "a larger fit"):
            m.unpack(_head_bytes(good, f"head_{field}", *values), {TABLE_ID: TABLE})
        with pytest.raises(m.FormatError, match="more noise" if part == "noise" else "a larger fit"):
            _pulses(dataclasses.replace(good, head=dataclasses.replace(good.head, **{field: tuple(values)})))


def test_a_measured_head_is_a_number_with_its_error():
    good = _record(5)
    assert good.head.state == 0
    for field in HEAD_NUMBERS:
        for at in range(3):
            for bad in (NAN, math.inf) + ((0.0, -1.0) if field.endswith(("error", "fit", "noise")) else ()):
                values = [2.0, 2.0, 2.0] if field.endswith("error") else [0.5, 0.5, 0.5]
                values[at] = bad
                with pytest.raises(m.FormatError, match="head"):
                    m.unpack(_head_bytes(good, field, *values), {TABLE_ID: TABLE})
                with pytest.raises(m.FormatError, match="head"):
                    _pulses(dataclasses.replace(good, head=dataclasses.replace(
                        good.head, **{field.removeprefix("head_"): tuple(values)})))
    for field in ("head_cameras", "head_used"):  # measured by no camera, or from no point
        with pytest.raises(m.FormatError, match="head"):
            m.unpack(_head_bytes(good, field, 0), {TABLE_ID: TABLE})
    with pytest.raises(m.FormatError, match="head"):
        m.unpack(_head_bytes(good, "head_flags", 2), {TABLE_ID: TABLE})


def test_a_head_names_only_cameras_that_were_measured():
    for status in list(m.Status)[1:]:
        record = _record(5, status=(0, 0, 0, 0, status))
        m.unpack(_head_bytes(record, "head_cameras", 0b00011), {TABLE_ID: TABLE})
        with pytest.raises(m.FormatError, match="head"):
            m.unpack(_head_bytes(record, "head_cameras", 0b10011), {TABLE_ID: TABLE})
    with pytest.raises(m.FormatError, match="head"):
        m.unpack(_head_bytes(_record(5), "head_cameras", 0b100000), {TABLE_ID: TABLE})


def test_a_head_not_measured_says_why_and_carries_no_number():
    good = _record(5)
    for state, why in ((0, 7), (2, 0), (1, 0), (1, 7), (3, 7), (2, 8), (2, 9), (2, 12)):
        with pytest.raises(m.FormatError, match="head"):
            _pulses(dataclasses.replace(good, head=dataclasses.replace(m.Head(why=m.Why.CAMERA), state=state, why=why)))
        with pytest.raises(m.FormatError, match="head"):
            _pulses(dataclasses.replace(good, head=dataclasses.replace(good.head, state=state, why=why)))
    for why in list(m.Why)[1:]:
        record = _record(5, head=m.Head(why=why, flags=m.HEAD_PROVISIONAL))
        assert m.unpack(_pulses(record), {TABLE_ID: TABLE}).records[0].head.why == why
    record = _record(5, head=m.Head(why=m.Why.CAMERA))
    for field in HEAD_NUMBERS:
        for at in range(3):  # the last value, or 0, is never sent in place of "not measured"
            for number in (0.0, 1.0):
                values = [NAN, NAN, NAN]
                values[at] = number
                with pytest.raises(m.FormatError, match="head"):
                    m.unpack(_head_bytes(record, field, *values), {TABLE_ID: TABLE})
    for field in ("head_cameras", "head_used", "head_left_out"):
        with pytest.raises(m.FormatError, match="head"):
            m.unpack(_head_bytes(record, field, 1), {TABLE_ID: TABLE})


@pytest.mark.parametrize("entry", [m.HeadEntry(), m.HeadEntry("fixture-head@1", ""), m.HeadEntry("", "0011223344556677")])
def test_a_table_without_a_shape_or_a_calibration_has_no_head(entry):
    table = dataclasses.replace(TABLE, head=entry)
    header = dataclasses.replace(PULSES, table_id=m.table_id(table))
    measured = _record(5)
    for why in m.Why:
        record = dataclasses.replace(measured, head=m.Head(why=why) if why else measured.head)
        if why in (m.Why.NOT_CALIBRATED, m.Why.NOT_SET):
            m.pack_pulses(header, table, [record])
        else:
            with pytest.raises(m.FormatError, match="head"):
                m.pack_pulses(header, table, [record])


def test_the_table_ends_with_the_head():
    table = m.unpack(_bytes("table_example"), {}).table
    assert table.head == m.HeadEntry("fixture-head@1", "0011223344556677")
    assert _bytes("table_example").endswith(b',"head":{"shape":"fixture-head@1","calibration":"0011223344556677"}}')
    assert m.table_json(dataclasses.replace(table, head=m.HeadEntry())).endswith(b',"head":{"shape":"","calibration":""}}')


def test_the_largest_message_fits():
    """Every limit at once: two records, and the table that lays them out, each in one datagram."""
    table = golden.largest_table()
    assert m.record_bytes(table) == 148 + 12 * 5 * 36 + 12 * 2 * 48 + 4 * 64 + 4 * 32 == 3844
    sizes = {name: len(_bytes(name)) for name in ("largest", "largest_table")}
    assert sizes["largest"] == m.HEADER_BYTES + 2 * m.record_bytes(table) == 7720
    assert sizes["largest_table"] == m.HEADER_BYTES + len(m.table_json(table)) <= 8192 == m.MAX_BYTES
    text = CONTRACT.read_text(encoding="utf-8")
    assert f"**{sizes['largest']} bytes**" in text and f"is {sizes['largest_table']} bytes" in text


def test_a_version_1_message_is_refused_by_its_version():
    for name in ("table_example", "one_set"):
        data = bytearray(_bytes(name))
        struct.pack_into("<H", data, 4, 1)
        with pytest.raises(m.FormatError, match="format version 1, not 2"):
            m.unpack(bytes(data), {TABLE_ID: TABLE})


def test_a_lost_camera_cannot_carry_a_keypoint():
    lost = (0, 0, m.Status.CAMERA_LOST, 0, 0)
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
        table(cameras=(dataclasses.replace(TABLE.cameras[0], keypoints=tuple(f"k{i}" for i in range(m.MAX_KEYPOINTS + 1))),)
              + TABLE.cameras[1:]),
        table(cameras=(dataclasses.replace(TABLE.cameras[0], slot=1),) + TABLE.cameras[1:]),
        table(cameras=TABLE.cameras[:-1]),
        table(cameras=(dataclasses.replace(TABLE.cameras[0], model=""),) + TABLE.cameras[1:]),
        table(cameras=(dataclasses.replace(TABLE.cameras[0], model="m" * 65),) + TABLE.cameras[1:]),
        table(cameras=(dataclasses.replace(TABLE.cameras[0], role="face_r"),) + TABLE.cameras[1:]),
        table(pairs=TABLE.pairs + (m.PairEntry("third", (0, 2), ()),)),
        table(pairs=(m.PairEntry("same", (1, 1), ()),)),
        table(pairs=(m.PairEntry("far", (0, 5), ()),)),
        table(head=m.HeadEntry("s" * 65, "")),
        table(head=m.HeadEntry("", "c" * 17)),
        table(head=m.HeadEntry("tab\there", "")),
        table(head=None),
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
        "version 3": patched(4, "<H", 3),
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


_SAYS_A_COUNT = re.compile(
    r"\bSLOTS = \d|\bkSlots = \d|\bBATCH = \d|\bkBatch = \d|<[^<>;]*\b(?:uint8_t|Keypoint|FrameRef|bool|size_t), [345]>"
    r"|range\([345]\)|\b(?:[345]|[Ff]our|[Ff]ive|FOUR|FIVE) (?:\[\[camera|behavior |face |body )*(?:cameras?|frames|slots|entries|roles)\b"
    r"|\blist of [345]\b|needs [345]\b|\b(?:not |are |slots?,? )0 to [345]\b|# (?:always )?(?:four|five)\b|\bone of (?:four|five)\b")
_NOT_A_COUNT = ("signal {i} has",  # a page row's entries
                "pixel format {pixel_format}: 0 to 3")


def test_nothing_says_four():
    """How many cameras there are is said once in each language: `kSlots` in message.hpp, `SLOTS` in message.py."""
    found = []
    for folder in ("include", "src", "wl_xspectator"):
        for path in sorted((ROOT / folder).rglob("*")):
            if path.suffix not in (".hpp", ".cpp", ".cu", ".py") or path.name in ("message.hpp", "message.py"):
                continue
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if _SAYS_A_COUNT.search(line) and not any(allowed in line for allowed in _NOT_A_COUNT):
                    found.append(f"{path.relative_to(ROOT)}:{number}: {line.strip()}")
    assert found == []
    assert m.SLOTS == 5 and "kSlots = 5;" in (ROOT / "include/xspectator/message.hpp").read_text(encoding="utf-8")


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
