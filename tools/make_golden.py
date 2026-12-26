#!/usr/bin/env python3
"""Writes the signals message's golden files, `tests/golden/message-v2/`, from `wl_xspectator.message`.

    python3 tools/make_golden.py            # write them
    python3 tools/make_golden.py --check    # say what differs from what the code makes now; exit 1 if anything

The names, the table and every number below are **fixtures**, not a list of signals the lab uses: that list is
settled with the PI when the first task needs one (the plan's Call 14). Every float is one that f32 holds exactly,
so the bytes do not depend on rounding.
"""

from __future__ import annotations

import argparse
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wl_xspectator import message as m  # noqa: E402

FOLDER = ROOT / "tests" / "golden" / "message-v2"
NAN = float("nan")
RUN = 0x5EED0001
SENT_NS = 1_766_102_400_000_000_000  # a lab-clock-like number; nothing is measured here
RATE_HZ = 100

FACE = ("eye_l", "eye_r", "nose", "mouth_top", "mouth_low", "mouth_l", "mouth_r", "tongue", "chin", "ear_l",
        "ear_r", "head_top")
BODY = ("hand_l", "hand_r", "wrist_l", "wrist_r", "elbow_l", "elbow_r", "shoulder_l", "shoulder_r", "hip_l",
        "hip_r", "foot_l", "foot_r")
SIGNALS = ("hand_up_l", "hand_up_r", "hand_at_lever", "mouth_open", "licking", "face_to_screen", "present", "moving",
           "in_place", "still")
SOUND = ("mic_l_level", "mic_r_level", "voice_band", "lick_band", "room_level", "shaking")
HEAD = m.HeadEntry("fixture-head@1", "0011223344556677")
FACE_SLOTS = (0, 1, 4)


def example_table() -> m.Table:
    """5 cameras x 12 keypoints, 2 pairs x 0 points, 10 signals, 6 sound features, and a head."""
    cameras = tuple(
        m.CameraEntry(slot, role, "fixture@1", FACE if slot in FACE_SLOTS else BODY)
        for slot, role in enumerate(("face_l", "face_r", "body_l", "body_r", "face_f"))
    )
    pairs = (m.PairEntry("face", (0, 1), ()), m.PairEntry("body", (2, 3), ()))
    return m.Table(cameras, pairs, SIGNALS, SOUND, HEAD)


def escapes_table() -> m.Table:
    """Names that JSON must escape: a quote, a backslash, two- three- and four-byte UTF-8. Each is at most 16 bytes.
    It has no head: no shape, no calibration."""
    cameras = (
        m.CameraEntry(0, "face \"l\"", "fixture@1", ("back\\slash", "café", "→ arrow", "smile \U0001F600")),
        m.CameraEntry(1, "face_r", "", ()),
        m.CameraEntry(2, "côté", "fixture@1", ("手",)),
        m.CameraEntry(3, "body_r", "", ()),
        m.CameraEntry(4, "face_f", "", ()),
    )
    return m.Table(cameras, (m.PairEntry("päir", (2, 0), ("é",)),), ("signäl",), ("♫",))


def largest_table() -> m.Table:
    """Every limit at once: 5 x 36 keypoints, 2 pairs x 48 points, 64 signals, 32 sound features, every name 16
    bytes, every model and the head's shape 64, the calibration's id 16."""
    def names(prefix: str, count: int) -> tuple[str, ...]:
        return tuple(f"{prefix}{i:0{m.MAX_NAME_BYTES - len(prefix)}d}" for i in range(count))

    cameras = tuple(
        m.CameraEntry(slot, f"role{slot:012d}", f"model{slot}@" + "v" * (m.MAX_MODEL_BYTES - 7),
                      names(f"k{slot}_", m.MAX_KEYPOINTS))
        for slot in range(m.SLOTS)
    )
    pairs = tuple(m.PairEntry(f"pair{p:012d}", (2 * p, 2 * p + 1), names(f"p{p}_", m.MAX_POINTS))
                  for p in range(m.MAX_PAIRS))
    return m.Table(cameras, pairs, names("signal_", m.MAX_SIGNALS), names("sound_", m.MAX_SOUND),
                   m.HeadEntry("shape@" + "v" * (m.MAX_MODEL_BYTES - 6), "c" * m.MAX_NAME_BYTES))


def crc_zero_table() -> m.Table:
    """The example table with its last signal renamed so that the table's CRC-32 is 0: its id is then 1.

    CRC-32 is affine over GF(2) for a fixed length, so ten characters from "`" to "o" (whose low four bits are
    free) give 40 bits, of which 32 are solved for and the rest left 0."""
    base = example_table()
    unknowns = 40
    chars = [0x60] * (unknowns // 4)

    def table(chars: list[int]) -> m.Table:
        return m.Table(base.cameras, base.pairs, base.signals[:-1] + ("zero_" + bytes(chars).decode(),), base.sound,
                       base.head)

    def crc(chars: list[int]) -> int:
        return zlib.crc32(m.table_json(table(chars)))

    origin = crc(chars)
    columns = []
    for i in range(unknowns):
        trial = list(chars)
        trial[i // 4] |= 1 << (i % 4)
        columns.append(crc(trial) ^ origin)
    # Solve sum(x_i * columns[i]) = origin over GF(2). Each row is one CRC bit: the unknowns' coefficients in bits
    # 0 to 39, the right-hand side in bit 40.
    rows = [sum(((columns[i] >> bit) & 1) << i for i in range(unknowns)) | (((origin >> bit) & 1) << unknowns)
            for bit in range(32)]
    pivots = []
    for col in range(unknowns):
        found = next((r for r in range(len(pivots), 32) if rows[r] >> col & 1), None)
        if found is None:
            continue
        top = len(pivots)
        rows[top], rows[found] = rows[found], rows[top]
        for r in range(32):
            if r != top and rows[r] >> col & 1:
                rows[r] ^= rows[top]
        pivots.append(col)
    assert len(pivots) == 32, "no solution with these characters"
    for row, col in enumerate(pivots):
        if rows[row] >> unknowns & 1:
            chars[col // 4] |= 1 << (col % 4)
    solved = table(chars)
    assert zlib.crc32(m.table_json(solved)) == 0
    return solved


def _keypoints(table: m.Table, status: tuple[int, ...], shift: float) -> tuple:
    return tuple(
        tuple(
            (NAN, NAN, 0.0) if status[slot] != m.Status.MEASURED
            else (100.0 + 16.25 * j + shift, 50.0 + 8.5 * slot + shift, (j % 9) / 8)
            for j in range(len(camera.keypoints))
        )
        for slot, camera in enumerate(table.cameras)
    )


def _points(table: m.Table, shift: float) -> tuple:
    return tuple(tuple((1.25 * j + shift, -2.5 * p, 300.0 + j) for j in range(len(pair.points)))
                 for p, pair in enumerate(table.pairs))


def _head(table: m.Table, status: tuple[int, ...], shift: float) -> m.Head:
    """Measured by the face cameras that are; not measured without one, or in a table without a head."""
    if not (table.head.shape and table.head.calibration):
        return m.Head()
    used = [slot for slot in FACE_SLOTS if status[slot] == m.Status.MEASURED]
    if not used:
        return m.Head(why=m.Why.CAMERA)
    return m.Head(0, m.Why.NONE, 0, sum(1 << slot for slot in used), 7 * len(used), 1, (12.5 + shift, -20.25, 305.0),
                  (1.5, 1.25, 3.5), (1.0, 0.75, 2.5), (0.5, 0.25, 0.75), (-15.5 + shift, 4.75, 2.25), (2.0, 1.75, 1.0),
                  (1.5, 1.625, 0.75), (1.25, 1.5, 0.375))


def record(table: m.Table, set_: int, **change) -> m.Record:
    """One set, everything measured and known, unless `change` says otherwise."""
    status = change.pop("status", (m.Status.MEASURED,) * m.SLOTS)
    shift = 0.5 * (set_ % 7)
    fields = dict(
        set=set_,
        mid_rig_ns=SENT_NS - 9_000_000 + 10_000_000 * (set_ % 10),
        rig_error_ns=250_000,
        mid_lab_ns=SENT_NS - 8_000_000 + 10_000_000 * (set_ % 10),
        lab_error_ns=400_000,
        skipped=0,
        flags=0,
        present=sum(1 << k for k in range(m.SLOTS) if status[k] not in m.STATUS_NO_FRAME),
        status=tuple(status),
        keypoints=_keypoints(table, status, shift),
        points3d=_points(table, shift),
        signals=tuple(m.SignalState(m.State.ON if i % 3 == 0 else m.State.OFF, m.Why.NONE, 2 * i + set_ % 5)
                      for i in range(len(table.signals))),
        sound=tuple(-30.0 + 2.5 * i + shift for i in range(len(table.sound))),
        head=_head(table, status, shift),
    )
    fields.update(change)
    return m.Record(**fields)


def header(table: m.Table, kind: m.Kind, flags: int = m.HEADER_RIG_CLOCK) -> m.Header:
    return m.Header(kind, RUN, m.table_id(table), SENT_NS, RATE_HZ, flags)


def goldens() -> dict[str, bytes]:
    """Every golden file's name and bytes, as the code makes them now."""
    example, largest = example_table(), largest_table()
    out: dict[str, bytes] = {}
    for name, table in (("table_example", example), ("table_escapes", escapes_table()),
                        ("table_crc_zero", crc_zero_table()), ("largest_table", largest)):
        out[name] = m.pack_table(header(table, m.Kind.TABLE), table)

    def pulses(*records: m.Record, table: m.Table = example, flags: int = m.HEADER_RIG_CLOCK) -> bytes:
        return m.pack_pulses(header(table, m.Kind.PULSES, flags), table, records)

    out["one_set"] = pulses(record(example, 0))
    out["two_sets"] = pulses(record(example, 101), record(example, 100))

    lost = (m.Status.MEASURED, m.Status.MEASURED, m.Status.CAMERA_LOST, m.Status.MEASURED,
            m.Status.MEASURED)
    by_camera = tuple(
        m.SignalState(m.State.NOT_MEASURED, m.Why.CAMERA, 3) if name in ("hand_up_l", "hand_at_lever", "moving")
        else m.SignalState(m.State.OFF, m.Why.NONE, 3) for name in example.signals
    )
    out["camera_lost"] = pulses(record(example, 412, status=lost, signals=by_camera),
                                record(example, 411, status=lost, signals=by_camera))

    each_why = tuple(m.SignalState(m.State.ON if why == m.Why.NONE else m.State.NOT_MEASURED, why, why)
                     for why in m.Why)
    reasons = (m.Status.MEASURED, m.Status.NO_FRAME, m.Status.LAMP_WRONG, m.Status.NO_MODEL, m.Status.BLOCKED)
    sound = (NAN,) + tuple(-20.0 - i for i in range(1, len(SOUND)))
    out["each_why"] = pulses(
        record(example, 9, status=reasons, signals=each_why, sound=sound,
               head=m.Head(why=m.Why.LIKELIHOOD, flags=m.HEAD_PROVISIONAL)),
        record(example, 8, status=(m.Status.MEASURED, m.Status.NOT_DUE) + (m.Status.MEASURED,) * 3, signals=each_why,
               sound=sound))
    out["no_head"] = pulses(record(escapes_table(), 12), table=escapes_table())

    unknown = dict(rig_error_ns=m.UNKNOWN_ERROR, mid_lab_ns=0, lab_error_ns=m.UNKNOWN_ERROR,
                   flags=m.RECORD_ARRIVAL_TIME | m.RECORD_SOUND_BY_ARRIVAL)
    out["clock_unknown"] = pulses(record(example, 31, **unknown), record(example, 30, **unknown), flags=0)

    out["skipped_saturated"] = pulses(record(example, 200_000, skipped=m.SKIPPED_MAX),
                                      record(example, 70_000, skipped=5))

    out["largest"] = pulses(record(largest, 2**40 + 1), record(largest, 2**40), table=largest)
    return out


def check(folder: Path = FOLDER) -> list[str]:
    """What differs between `folder` and what the code makes now: an empty list if nothing."""
    made = goldens()
    found = {path.stem: path.read_bytes() for path in folder.glob("*.bin")}
    problems = [f"{name}.bin is missing" for name in made if name not in found]
    problems += [f"{name}.bin is not the code's" for name in made if name in found and found[name] != made[name]]
    problems += [f"{name}.bin is not made by this tool" for name in found if name not in made]
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="compare, write nothing")
    args = parser.parse_args(argv)
    if args.check:
        problems = check()
        for problem in problems:
            print(problem)
        return 1 if problems else 0
    FOLDER.mkdir(parents=True, exist_ok=True)
    for name, data in goldens().items():
        (FOLDER / f"{name}.bin").write_bytes(data)
    return 0


if __name__ == "__main__":
    sys.exit(main())
