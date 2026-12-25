#!/usr/bin/env python3
"""Writes the frame record's golden files, `tests/golden/frame-v1/`, from `wl_xspectator.frames`.

    python3 tools/make_golden_frames.py            # write them
    python3 tools/make_golden_frames.py --check    # say what differs from what the code makes now; exit 1 if anything

Three records of 192 x 120 `mono8` of slot 2, and one of slot 5 that both readings refuse
(`docs/contracts/frame-record.md`). Every number is a fixture: no camera's.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wl_xspectator import frames  # noqa: E402

FOLDER = ROOT / "tests" / "golden" / "frame-v1"
WIDTH, HEIGHT, SLOT = 192, 120, 2
PIXEL_RULE = "pixel (x, y) of record k is (x + 3 y + 50 k) mod 256, x right and y down from the top left"


def image(k: int) -> np.ndarray:
    """Record k's pixels, by `PIXEL_RULE`."""
    y, x = np.mgrid[0:HEIGHT, 0:WIDTH]
    return ((x + 3 * y + 50 * k) % 256).astype(np.uint8)


#: Each record's fields but the pixels: low, high and unknown barcode; lines read and not; triggers and gain known and
#: not; an arrival known and not; a camera clock before its zero.
FIELDS = (
    dict(barcode=0, frame=0, pulse=1000, camera_ns=-2_000_000, exposure_ns=2_000_000, arrived_ns=0, lines=0,
         lines_read=0b100, triggers=12345, gain_mdb=0),
    dict(barcode=1, frame=1, pulse=1001, camera_ns=8_000_000, exposure_ns=2_000_000, arrived_ns=987_654_321_000,
         lines=0b100, lines_read=0b100, triggers=12346, gain_mdb=-1500),
    dict(barcode=2, frame=3, pulse=1003, camera_ns=28_000_000, exposure_ns=2_000_000, arrived_ns=987_674_321_000,
         lines=0, lines_read=0, triggers=frames.TRIGGERS_UNKNOWN, gain_mdb=frames.GAIN_UNKNOWN),
)


def records() -> list[frames.Record]:
    return [frames.Record(slot=SLOT, width=WIDTH, height=HEIGHT, pixels=image(k).tobytes(), **fields)
            for k, fields in enumerate(FIELDS)]


def goldens() -> dict[str, bytes]:
    """Each golden file's name and bytes, as the code makes them now."""
    made = records()
    described = {"pixels": PIXEL_RULE, "records": [
        {"slot": r.slot, "width": r.width, "height": r.height, "bits": r.bits, "pixel_format": int(r.pixel_format),
         **{k: int(v) for k, v in fields.items()}} for r, fields in zip(made, FIELDS)]}
    five = bytearray(frames.pack(made[0]))
    five[6] = 5  # the slot: no record may say it, so it is made by hand
    return {
        "three_frames.bin": b"".join(frames.pack(r) for r in made),
        "three_frames.json": (json.dumps(described, indent=1) + "\n").encode(),
        "slot_five.bin": bytes(five),
    }


def check(folder: Path = FOLDER) -> list[str]:
    """What differs between `folder` and what the code makes now: an empty list if nothing."""
    made = goldens()
    found = {path.name: path.read_bytes() for path in folder.iterdir() if path.is_file()}
    problems = [f"{name} is missing" for name in made if name not in found]
    problems += [f"{name} is not the code's" for name in made if name in found and found[name] != made[name]]
    problems += [f"{name} is not made by this tool" for name in found if name not in made]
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
        (FOLDER / name).write_bytes(data)
    return 0


if __name__ == "__main__":
    sys.exit(main())
