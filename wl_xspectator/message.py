"""The signals message, byte by byte: the reference for every reader, wl-xcon's included.

`docs/contracts/signals-message.md` is the contract; this module and `include/xspectator/message.hpp` are its two
readings, held to the same bytes by the golden files in `tests/golden/message-v2/`. Nothing here runs in a session:
the program sends with the C++.

A **table** names what the rows hold: each camera's keypoints, each pair's 3D points, the named signals and the sound
features. **Pulses** carry one or two records, newest first, laid out by the table whose id they carry. Packing and
reading apply the same rules, because packing reads back what it wrote before it returns it.
"""

from __future__ import annotations

import json
import math
import struct
import zlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import IntEnum

MAGIC = b"XSSG"
VERSION = 2
HEADER_BYTES = 32
MAX_BYTES = 8192
MAX_TABLE_BYTES = MAX_BYTES - HEADER_BYTES  # 8160
RECORD_FIXED_BYTES = 148

SLOTS = 5
MAX_KEYPOINTS = 36  # a camera's
MAX_PAIRS = 2
MAX_POINTS = 48  # a pair's
MAX_SIGNALS = 64
MAX_SOUND = 32
MAX_NAME_BYTES = 16  # a keypoint's, a point's, a signal's, a sound feature's, a pair's, a role's, a calibration's
MAX_MODEL_BYTES = 64  # a model's and a head shape's, "<name>@<version>"

UNKNOWN_ERROR = 0xFFFFFFFF  # an error of ± this many ns means "unknown"
SKIPPED_MAX = 0xFFFF  # `skipped` stops here: "this many or more"

HEADER_RIG_CLOCK = 0x0001  # header flag bit 0: times are on the rig's clock, which is trusted
RECORD_ARRIVAL_TIME = 0x01  # record flag bit 0: the exposure's middle is only its arrival
RECORD_SOUND_BY_ARRIVAL = 0x02  # record flag bit 1: the sound features are placed by arrival
HEAD_PROVISIONAL = 0x01  # head flag bit 0: the head shape is provisional

_HEADER = struct.Struct("<4sHBBIIqHHI")
_FIXED = struct.Struct(f"<QqIIqHBB{SLOTS}B3s6BH24f")
_SIGNAL = struct.Struct("<BBH")
assert _HEADER.size == HEADER_BYTES and _FIXED.size == RECORD_FIXED_BYTES and _SIGNAL.size == 4


class Kind(IntEnum):
    TABLE = 1
    PULSES = 2


class State(IntEnum):
    OFF = 0
    ON = 1
    NOT_MEASURED = 2


class Why(IntEnum):
    NONE = 0
    CAMERA = 1
    LAMP = 2
    MODEL = 3
    SOUND_INPUT = 4
    NOT_CALIBRATED = 5
    NOT_SET = 6
    LIKELIHOOD = 7
    # 8 (no data) and 9 (learning) are the page message's own, and are refused here.
    BLOCKED = 10
    TOO_ROUGH = 11


class Status(IntEnum):
    MEASURED = 0
    NO_FRAME = 1
    CAMERA_LOST = 2
    LAMP_WRONG = 3
    NO_MODEL = 4
    NOT_DUE = 5  # this camera's frame was not taken in this set, by the plan
    BLOCKED = 6  # something of the rig stands in this camera's view


#: The statuses of a slot whose frame is not in the set: its `present` bit is 0. A slot measured has it 1; the lamp's
#: and the model's say nothing of it.
STATUS_NO_FRAME = frozenset({Status.NO_FRAME, Status.CAMERA_LOST, Status.NOT_DUE, Status.BLOCKED})
_NO_FRAME = frozenset(map(int, STATUS_NO_FRAME))
_WHYS = frozenset(map(int, Why))


class FormatError(ValueError):
    """The bytes, or what was to be packed, break the contract. Nothing was read or written."""


class UnknownTable(FormatError):
    """Pulses laid out by a table this reader does not hold. Never read with another table."""

    def __init__(self, table_id: int) -> None:
        super().__init__(f"pulses under table {table_id:#010x}, which is not held")
        self.table_id = table_id


@dataclass(frozen=True)
class CameraEntry:
    slot: int
    role: str
    model: str  # "<name>@<version>" from the model's folder; "" with no model loaded
    keypoints: tuple[str, ...]


@dataclass(frozen=True)
class PairEntry:
    name: str
    slots: tuple[int, int]
    points: tuple[str, ...]


@dataclass(frozen=True)
class HeadEntry:
    shape: str = ""  # "<name>@<version>" of the animal's head shape; "" with none
    calibration: str = ""  # the id of the cameras' calibration; "" with none


@dataclass(frozen=True)
class Table:
    cameras: tuple[CameraEntry, ...]  # one a slot, slot k at index k
    pairs: tuple[PairEntry, ...]
    signals: tuple[str, ...]
    sound: tuple[str, ...]
    head: HeadEntry = HeadEntry()


@dataclass(frozen=True)
class SignalState:
    state: int  # State
    why: int  # Why; not 0 exactly when the state is "not measured"
    changes: int  # onsets plus ends this run, running over at 65536


_NO_NUMBERS = (math.nan, math.nan, math.nan)


@dataclass(frozen=True)
class Head:
    """The head's place and direction in one set. As made here: not measured, for no calibration, with no number."""

    state: int = State.NOT_MEASURED  # 0 measured, 2 not measured
    why: int = Why.NOT_CALIBRATED  # Why; 0 exactly when measured
    flags: int = 0
    cameras: int = 0  # bit k: slot k's points were used
    used: int = 0  # points, all cameras together
    left_out: int = 0  # points left out as far off the fit
    mm: tuple[float, float, float] = _NO_NUMBERS  # x, y, z
    mm_error: tuple[float, float, float] = _NO_NUMBERS  # the total error, one standard deviation
    mm_fit: tuple[float, float, float] = _NO_NUMBERS  # the part of it that differs between heads on other points
    mm_noise: tuple[float, float, float] = _NO_NUMBERS  # the part of that that is new in each set
    deg: tuple[float, float, float] = _NO_NUMBERS  # turn, nod, tilt
    deg_error: tuple[float, float, float] = _NO_NUMBERS  # total, fit's and noise, as of the place
    deg_fit: tuple[float, float, float] = _NO_NUMBERS
    deg_noise: tuple[float, float, float] = _NO_NUMBERS


@dataclass(frozen=True)
class Record:
    set: int
    mid_rig_ns: int
    rig_error_ns: int
    mid_lab_ns: int  # 0: unknown
    lab_error_ns: int
    skipped: int
    flags: int
    present: int
    status: tuple[int, ...]  # Status, one a slot
    keypoints: tuple[tuple[tuple[float, float, float], ...], ...]  # per slot, per keypoint: x, y, likelihood
    points3d: tuple[tuple[tuple[float, float, float], ...], ...]  # per pair, per point: x, y, z in mm
    signals: tuple[SignalState, ...]
    sound: tuple[float, ...]
    head: Head = Head()


@dataclass(frozen=True)
class Header:
    kind: int  # Kind
    run: int
    table_id: int
    sent_ns: int
    rate_hz: int = 0
    flags: int = 0


@dataclass(frozen=True)
class Message:
    header: Header
    table: Table  # the table it carries, or the one its pulses were read by
    records: tuple[Record, ...]  # newest first; none in a table


# ---- The table ------------------------------------------------------------------------------------------------


def _check_text(text: object, what: str, most: int, empty: bool = False) -> None:
    if not isinstance(text, str):
        raise FormatError(f"{what} is not a string")
    try:
        size = len(text.encode("utf-8"))
    except UnicodeEncodeError:
        raise FormatError(f"{what} is not UTF-8") from None
    if size > most or (size == 0 and not empty):
        raise FormatError(f"{what} is {size} bytes; 1 to {most} allowed" if not empty else f"{what} is over {most} bytes")
    if any(ord(c) < 0x20 or ord(c) == 0x7F for c in text):
        raise FormatError(f"{what} holds a control character")


def _check_names(names: object, what: str, most: int) -> None:
    if not isinstance(names, tuple):
        raise FormatError(f"{what} is not a tuple")
    if len(names) > most:
        raise FormatError(f"{what}: {len(names)}, at most {most}")
    for name in names:
        _check_text(name, f"a name in {what}", MAX_NAME_BYTES)
    if len(set(names)) != len(names):
        raise FormatError(f"{what} names one thing twice")


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _check_table(table: Table) -> None:
    if not isinstance(table, Table):
        raise FormatError("not a Table")
    if not isinstance(table.cameras, tuple) or len(table.cameras) != SLOTS:
        raise FormatError(f"a table has {SLOTS} cameras")
    for k, camera in enumerate(table.cameras):
        if not isinstance(camera, CameraEntry) or not _is_int(camera.slot) or camera.slot != k:
            raise FormatError(f"camera {k} is not slot {k}")
        _check_text(camera.role, f"slot {k}'s role", MAX_NAME_BYTES)
        _check_text(camera.model, f"slot {k}'s model", MAX_MODEL_BYTES, empty=True)
        _check_names(camera.keypoints, f"slot {k}'s keypoints", MAX_KEYPOINTS)
        if camera.model == "" and camera.keypoints:
            raise FormatError(f"slot {k} has keypoints and no model")
    if len({camera.role for camera in table.cameras}) != SLOTS:
        raise FormatError("two cameras have one role")
    if not isinstance(table.pairs, tuple) or len(table.pairs) > MAX_PAIRS:
        raise FormatError(f"at most {MAX_PAIRS} pairs")
    for pair in table.pairs:
        if not isinstance(pair, PairEntry):
            raise FormatError("not a PairEntry")
        _check_text(pair.name, "a pair's name", MAX_NAME_BYTES)
        if (
            not isinstance(pair.slots, tuple) or len(pair.slots) != 2
            or not all(_is_int(s) and 0 <= s < SLOTS for s in pair.slots) or pair.slots[0] == pair.slots[1]
        ):
            raise FormatError(f"pair {pair.name!r}'s slots are not two different slots")
        _check_names(pair.points, f"pair {pair.name!r}'s points", MAX_POINTS)
    if len({pair.name for pair in table.pairs}) != len(table.pairs):
        raise FormatError("two pairs have one name")
    _check_names(table.signals, "signals", MAX_SIGNALS)
    _check_names(table.sound, "sound", MAX_SOUND)
    if not isinstance(table.head, HeadEntry):
        raise FormatError("not a HeadEntry")
    _check_text(table.head.shape, "the head's shape", MAX_MODEL_BYTES, empty=True)
    _check_text(table.head.calibration, "the head's calibration", MAX_NAME_BYTES, empty=True)


def table_json(table: Table) -> bytes:
    """The table's bytes in a table message: canonical JSON (the contract's "The table"). Raises `FormatError`."""
    _check_table(table)
    document = {
        "cameras": [
            {"slot": c.slot, "role": c.role, "model": c.model, "keypoints": list(c.keypoints)} for c in table.cameras
        ],
        "pairs": [{"name": p.name, "slots": list(p.slots), "points": list(p.points)} for p in table.pairs],
        "signals": list(table.signals),
        "sound": list(table.sound),
        "head": {"shape": table.head.shape, "calibration": table.head.calibration},
    }
    text = json.dumps(document, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode("ascii")
    if len(text) > MAX_TABLE_BYTES:
        raise FormatError(f"the table is {len(text)} bytes of JSON; at most {MAX_TABLE_BYTES}")
    return text


def _crc_id(text: bytes) -> int:
    return zlib.crc32(text) or 1


def table_id(table: Table) -> int:
    """CRC-32 (zlib's) of the table's JSON bytes; 1 where that is 0, so that an id is never 0."""
    return _crc_id(table_json(table))


def record_bytes(table: Table) -> int:
    """One record's length under `table`: 148 + 12ΣK + 12ΣP + 4S + 4F."""
    return (
        RECORD_FIXED_BYTES
        + 12 * sum(len(c.keypoints) for c in table.cameras)
        + 12 * sum(len(p.points) for p in table.pairs)
        + 4 * len(table.signals)
        + 4 * len(table.sound)
    )


def _table_from_document(document: object) -> Table:
    def listed(value: object, what: str) -> list:
        if not isinstance(value, list):
            raise FormatError(f"{what} is not a list")
        return value

    def entry(value: object, what: str) -> dict:
        if not isinstance(value, dict):
            raise FormatError(f"{what} is not an object")
        return value

    top = entry(document, "the table")
    cameras = tuple(
        CameraEntry(
            slot=c.get("slot"), role=c.get("role"), model=c.get("model"),
            keypoints=tuple(listed(c.get("keypoints"), "keypoints")),
        )
        for c in (entry(v, "a camera") for v in listed(top.get("cameras"), "cameras"))
    )
    pairs = tuple(
        PairEntry(name=p.get("name"), slots=tuple(listed(p.get("slots"), "slots")),
                  points=tuple(listed(p.get("points"), "points")))
        for p in (entry(v, "a pair") for v in listed(top.get("pairs"), "pairs"))
    )
    head = entry(top.get("head"), "the head")
    return Table(cameras, pairs, tuple(listed(top.get("signals"), "signals")), tuple(listed(top.get("sound"), "sound")),
                 HeadEntry(head.get("shape"), head.get("calibration")))


def _read_table(body: bytes, header_id: int) -> Table:
    try:
        document = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise FormatError("the table is not JSON") from None
    table = _table_from_document(document)
    if table_json(table) != body:
        raise FormatError("the table's JSON is not in its canonical form")
    if _crc_id(body) != header_id:
        raise FormatError("the table's id is not its CRC")
    return table


# ---- The header -----------------------------------------------------------------------------------------------


def _pack_header(header: Header, kind: Kind, records: int, size: int) -> bytes:
    if not isinstance(header, Header):
        raise FormatError("not a Header")
    if header.kind != kind:
        raise FormatError(f"the header says kind {header.kind}, packed as {int(kind)}")
    try:
        return _HEADER.pack(
            MAGIC, VERSION, int(kind), records, header.run, header.table_id, header.sent_ns, header.rate_hz,
            header.flags, size,
        )
    except struct.error as error:
        raise FormatError(f"a header field is out of range: {error}") from None


def _read_header(data: bytes) -> tuple[Header, int, int]:
    if len(data) < HEADER_BYTES:
        raise FormatError(f"{len(data)} bytes, shorter than a header")
    if len(data) > MAX_BYTES:
        raise FormatError(f"{len(data)} bytes, over {MAX_BYTES}")
    magic, version, kind, records, run, ident, sent_ns, rate_hz, flags, size = _HEADER.unpack_from(data)
    if magic != MAGIC:
        raise FormatError("not a signals message")
    if version != VERSION:
        raise FormatError(f"format version {version}, not {VERSION}")
    if kind not in (Kind.TABLE, Kind.PULSES):
        raise FormatError(f"kind {kind}")
    if (kind == Kind.TABLE and records != 0) or (kind == Kind.PULSES and records not in (1, 2)):
        raise FormatError(f"{records} records in kind {kind}")
    if ident == 0:
        raise FormatError("table id 0")
    if flags & ~HEADER_RIG_CLOCK:
        raise FormatError(f"header flags {flags:#06x}")
    if size != len(data) - HEADER_BYTES:
        raise FormatError(f"the header counts {size} bytes after it; there are {len(data) - HEADER_BYTES}")
    return Header(Kind(kind), run, ident, sent_ns, rate_hz, flags), records, size


# ---- Records --------------------------------------------------------------------------------------------------


def _pack_record(record: Record, table: Table) -> bytes:
    if not isinstance(record, Record):
        raise FormatError("not a Record")
    head = record.head
    if not isinstance(head, Head):
        raise FormatError("not a Head")
    try:
        parts = [
            _FIXED.pack(
                record.set, record.mid_rig_ns, record.rig_error_ns, record.lab_error_ns, record.mid_lab_ns,
                record.skipped, record.flags, record.present, *record.status,
                bytes(3), head.state, head.why, head.flags, head.cameras, head.used, head.left_out, 0,
                *head.mm, *head.mm_error, *head.mm_fit, *head.mm_noise, *head.deg, *head.deg_error, *head.deg_fit, *head.deg_noise,
            )
        ]
        if len(record.keypoints) != SLOTS:
            raise FormatError(f"keypoints for {len(record.keypoints)} slots")
        for camera, points in zip(table.cameras, record.keypoints):
            if len(points) != len(camera.keypoints) or any(len(p) != 3 for p in points):
                raise FormatError(f"slot {camera.slot}'s keypoints do not match its table")
            parts.append(struct.pack(f"<{3 * len(points)}f", *(v for p in points for v in p)))
        if len(record.points3d) != len(table.pairs):
            raise FormatError(f"points for {len(record.points3d)} pairs")
        for pair, points in zip(table.pairs, record.points3d):
            if len(points) != len(pair.points) or any(len(p) != 3 for p in points):
                raise FormatError(f"pair {pair.name!r}'s points do not match its table")
            parts.append(struct.pack(f"<{3 * len(points)}f", *(v for p in points for v in p)))
        if len(record.signals) != len(table.signals):
            raise FormatError(f"{len(record.signals)} signals; the table has {len(table.signals)}")
        parts += [_SIGNAL.pack(s.state, s.why, s.changes) for s in record.signals]
        if len(record.sound) != len(table.sound):
            raise FormatError(f"{len(record.sound)} sound features; the table has {len(table.sound)}")
        parts.append(struct.pack(f"<{len(record.sound)}f", *record.sound))
    except (struct.error, OverflowError, TypeError) as error:
        raise FormatError(f"a record field is out of range: {error}") from None
    return b"".join(parts)


def _triples(data: bytes, at: int, count: int) -> tuple[tuple[tuple[float, float, float], ...], int]:
    values = struct.unpack_from(f"<{3 * count}f", data, at)
    return tuple(tuple(values[3 * i: 3 * i + 3]) for i in range(count)), at + 12 * count


def _as_f32(value: float) -> float:
    return struct.unpack("<f", struct.pack("<f", value))[0]


def _check_head(head: Head, status: Sequence[int], table: Table) -> None:
    errors, fit, noise = (*head.mm_error, *head.deg_error), (*head.mm_fit, *head.deg_fit), (*head.mm_noise, *head.deg_noise)
    numbers = (*head.mm, *head.deg, *errors, *fit, *noise)
    if head.flags & ~HEAD_PROVISIONAL:
        raise FormatError(f"head flags {head.flags:#04x}")
    if head.state == 0:
        if head.why != Why.NONE:
            raise FormatError(f"a measured head with why {head.why}")
        if not all(map(math.isfinite, numbers)):
            raise FormatError("a measured head with a number that is not finite")
        if not all(e > 0 for e in errors + fit + noise):
            raise FormatError("a measured head with an error or a noise not above 0")
        if any(_as_f32(n) > _as_f32(f) for n, f in zip(noise, fit)):
            raise FormatError("a measured head with more noise than its fit's error")
        if any(_as_f32(f) > _as_f32(e) for f, e in zip(fit, errors)):
            raise FormatError("a measured head with a larger fit's error than its total error")
        if head.cameras == 0 or head.used == 0:
            raise FormatError("a measured head that rests on no camera or no point")
        if head.cameras >> SLOTS or any(head.cameras >> k & 1 and s != Status.MEASURED for k, s in enumerate(status)):
            raise FormatError(f"the head's cameras {head.cameras:#04x} name a slot that was not measured")
        if not (table.head.shape and table.head.calibration):
            raise FormatError("a measured head under a table with no head shape or no calibration")
        return
    if head.state != State.NOT_MEASURED or head.why == Why.NONE or head.why not in _WHYS:
        raise FormatError(f"head state {head.state} with why {head.why}; a head not measured always says why")
    if not all(map(math.isnan, numbers)) or head.cameras or head.used or head.left_out:
        raise FormatError("a head not measured that carries a number")
    if not (table.head.shape and table.head.calibration) and head.why not in (Why.NOT_CALIBRATED, Why.NOT_SET):
        raise FormatError(f"no head shape or no calibration, but the head's why is {head.why}")


def _read_record(data: bytes, at: int, table: Table) -> Record:
    set_, mid_rig, rig_error, lab_error, mid_lab, skipped, flags, present, *rest = _FIXED.unpack_from(data, at)
    status, (zeros, state, why, head_flags, cameras, used, left_out, zero, *numbers) = rest[:SLOTS], rest[SLOTS:]
    if flags & ~(RECORD_ARRIVAL_TIME | RECORD_SOUND_BY_ARRIVAL):
        raise FormatError(f"record flags {flags:#04x}")
    if any(zeros) or zero:
        raise FormatError("a zero byte is not 0")
    if present >> SLOTS:
        raise FormatError(f"cameras present {present:#04x}")
    for slot, s in enumerate(status):
        if s > Status.BLOCKED:
            raise FormatError(f"slot {slot}'s status {s}")
        has_frame = bool(present >> slot & 1)
        if (s == Status.MEASURED and not has_frame) or (s in _NO_FRAME and has_frame):
            raise FormatError(f"slot {slot}'s status {s} disagrees with its frame being present")
    if mid_lab == 0 and lab_error != UNKNOWN_ERROR:
        raise FormatError("lab time unknown, but its error is not")
    head = Head(state, why, head_flags, cameras, used, left_out, *(tuple(numbers[i: i + 3]) for i in range(0, 24, 3)))
    _check_head(head, status, table)
    at += RECORD_FIXED_BYTES
    keypoints = []
    for slot, camera in enumerate(table.cameras):
        points, at = _triples(data, at, len(camera.keypoints))
        for x, y, likelihood in points:
            if status[slot] != Status.MEASURED:
                if not (math.isnan(x) and math.isnan(y) and likelihood == 0.0):
                    raise FormatError(f"slot {slot} is not measured but carries a keypoint")
            elif not (math.isfinite(x) and math.isfinite(y) and 0.0 <= likelihood <= 1.0):
                raise FormatError(f"slot {slot} carries a keypoint that is not a place and a likelihood")
        keypoints.append(points)
    points3d = []
    for pair in table.pairs:
        points, at = _triples(data, at, len(pair.points))
        for point in points:
            if not (all(map(math.isfinite, point)) or all(map(math.isnan, point))):
                raise FormatError(f"pair {pair.name!r} carries a point that is neither a place nor NaN")
        points3d.append(points)
    signals = []
    for name in table.signals:
        state, why, changes = _SIGNAL.unpack_from(data, at)
        at += 4
        if state > State.NOT_MEASURED or why not in _WHYS:
            raise FormatError(f"signal {name!r}: state {state}, why {why}")
        if (state == State.NOT_MEASURED) != (why != Why.NONE):
            raise FormatError(f"signal {name!r}: state {state} with why {why}; not measured always says why")
        signals.append(SignalState(state, why, changes))
    sound = struct.unpack_from(f"<{len(table.sound)}f", data, at)
    if any(math.isinf(v) for v in sound):
        raise FormatError("a sound feature is infinite")
    return Record(
        set_, mid_rig, rig_error, mid_lab, lab_error, skipped, flags, present, tuple(status), tuple(keypoints),
        tuple(points3d), tuple(signals), tuple(sound), head,
    )


# ---- Messages -------------------------------------------------------------------------------------------------


def pack_table(header: Header, table: Table) -> bytes:
    """A table message. `header.table_id` must be `table_id(table)`. Raises `FormatError`."""
    body = table_json(table)
    if header.table_id != _crc_id(body):
        raise FormatError("the header's table id is not the table's")
    data = _pack_header(header, Kind.TABLE, 0, len(body)) + body
    unpack(data, {})
    return data


def pack_pulses(header: Header, table: Table, records: Sequence[Record]) -> bytes:
    """A pulses message of one or two records, newest first. Raises `FormatError`, as a reader would."""
    if header.table_id != table_id(table):
        raise FormatError("the header's table id is not the table's")
    if not 1 <= len(records) <= 2:
        raise FormatError(f"{len(records)} records; 1 or 2")
    body = b"".join(_pack_record(record, table) for record in records)
    data = _pack_header(header, Kind.PULSES, len(records), len(body)) + body
    unpack(data, {header.table_id: table})
    return data


def unpack(data: bytes, tables: Mapping[int, Table]) -> Message:
    """Reads one message. Pulses are read only by the table whose id they carry, from `tables`: `UnknownTable`
    otherwise. Raises `FormatError` for anything the contract does not allow."""
    data = bytes(data)
    header, count, size = _read_header(data)
    if header.kind == Kind.TABLE:
        return Message(header, _read_table(data[HEADER_BYTES:], header.table_id), ())
    table = tables.get(header.table_id)
    if table is None:
        raise UnknownTable(header.table_id)
    each = record_bytes(table)
    if size != count * each:
        raise FormatError(f"{size} bytes of records; {count} records of this table are {count * each}")
    records = tuple(_read_record(data, HEADER_BYTES + k * each, table) for k in range(count))
    if count == 2 and records[0].set <= records[1].set:
        raise FormatError("records not newest first")
    return Message(header, table, records)


def _sets_without_table(data: bytes, count: int, size: int) -> list[int]:
    """The sets of pulses whose table is not held: their fixed parts can be found without it."""
    if size % count or size // count < RECORD_FIXED_BYTES:
        raise FormatError(f"{size} bytes do not hold {count} records")
    sets = [struct.unpack_from("<Q", data, HEADER_BYTES + k * (size // count))[0] for k in range(count)]
    if count == 2 and sets[0] <= sets[1]:
        raise FormatError("records not newest first")
    return sets


class Reader:
    """Takes messages as they arrive and gives each record once, oldest first. The reference for wl-xcon's.

    It learns tables from table messages, and reads pulses only by the table whose id they carry. It only goes
    forward: a late message of this run, or of the run before, gives nothing. A refused message raises
    `FormatError` and changes nothing."""

    def __init__(self) -> None:
        self.lost = 0  #: sets between the records given with no record, that the sender did not say it skipped
        self.restarts = 0  #: new run numbers after the first
        self.unknown_table = 0  #: records under a table not held: counted once each, never given
        self._tables: dict[int, Table] = {}
        self._run: int | None = None
        self._run_before: int | None = None
        self._set: int | None = None  # the newest set passed, in this run

    def accept(self, data: bytes) -> list[Record]:
        """The records in `data` not given before, oldest first."""
        data = bytes(data)
        header, count, size = _read_header(data)
        if header.kind == Kind.TABLE:
            self._tables[header.table_id] = unpack(data, {}).table
            return []
        if header.table_id not in self._tables:
            sets = _sets_without_table(data, count, size)
            if self._enter(header.run):
                for set_ in reversed(sets):
                    if self._set is None or set_ > self._set:
                        self.unknown_table += 1
                        self._set = set_
            return []
        message = unpack(data, self._tables)
        if not self._enter(header.run):
            return []
        new = []
        for record in reversed(message.records):
            if self._set is not None:
                if record.set <= self._set:
                    continue
                gap = record.set - self._set - 1
                self.lost += gap - (gap if record.skipped == SKIPPED_MAX else min(record.skipped, gap))
            self._set = record.set
            new.append(record)
        return new

    def _enter(self, run: int) -> bool:
        """False for the run before this one, whose messages are late."""
        if run != self._run:
            if run == self._run_before:
                return False
            if self._run is not None:
                self.restarts += 1
            self._run_before, self._run, self._set = self._run, run, None
        return True
