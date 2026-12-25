#!/usr/bin/env python3
"""Writes `tests/fixtures/head/`: an invented head, as marks on a made-up scan, as a head shape, and for the simulation.

    python3 tools/make_head_fixture.py            # write them
    python3 tools/make_head_fixture.py --check    # say whether they are what the code makes now; exit 1 if not

**INVENTED: no animal's head, and no scan.** Every place, direction and error below is ASSUMED, a round number made up for
the tests; a few are uneven from left to right, so that a mirrored step shows. `marks.json` holds the marks as a scan lying
in some other place and direction would give them, `shape.json` what `headshape.from_marks` makes of them, marked as
accepted (by nobody: a fixture), and `outward.json` the way the surface faces at each point, which only the simulated head uses.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wl_xspectator import headshape  # noqa: E402

FOLDER = ROOT / "tests" / "fixtures" / "head"
NAME, VERSION = "invented", 1
#: name: (place in the head's frame, mm; error, mm; which way the surface faces there)
POINTS = {
    "eye_in_l": ((9.0, -1.0, 1.0), 0.5, (-0.1, 0.0, 1.0)),
    "eye_out_l": ((21.0, 1.0, -1.0), 0.5, (0.7, 0.0, 0.7)),
    "eye_in_r": ((-9.0, -1.0, 1.0), 0.5, (0.1, 0.0, 1.0)),
    "eye_out_r": ((-21.0, 1.0, -1.0), 0.5, (-0.7, 0.0, 0.7)),
    "bridge": ((0.5, 2.0, 9.0), 0.5, (0.0, 0.1, 1.0)),
    "nose": ((-0.5, -28.0, 26.0), 0.5, (0.0, 0.0, 1.0)),
    "brow_l": ((15.0, 14.0, 6.0), 2.0, (0.3, 0.5, 0.8)),
    "brow_r": ((-16.0, 14.0, 6.0), 2.0, (-0.3, 0.5, 0.8)),
    "ear_l": ((47.0, 6.0, -50.0), 2.0, (0.95, 0.0, 0.1)),
    "ear_r": ((-48.0, 6.0, -52.0), 2.0, (-0.95, 0.0, 0.1)),
    "crown": ((1.0, 48.0, -24.0), 3.0, (0.0, 0.9, 0.4)),
}
ZERO = {"orbit_l": (16.0, -12.0, 2.0), "orbit_r": (-16.0, -12.0, 2.0), "ear_canal_l": (38.0, -12.0, -55.0),
        "ear_canal_r": (-38.0, -12.0, -55.0)}
ZERO_ERROR_MM = 1.0
SCAN_ANGLES, SCAN_PLACE = (160.0, -35.0, 70.0), np.array([120.0, -45.0, 310.0])  # how the made-up scan lies


def _in_scan(place) -> tuple[float, ...]:
    return tuple(round(float(v), 9) for v in headshape.rotation(*SCAN_ANGLES) @ np.array(place) + SCAN_PLACE)


def marks() -> headshape.Marks:
    points = tuple(headshape.Point(name, _in_scan(place), error) for name, (place, error, _) in POINTS.items())
    return headshape.Marks(NAME, VERSION, points, {key: (_in_scan(place), ZERO_ERROR_MM) for key, place in ZERO.items()})


def _lines(values: dict) -> str:
    return "{\n  " + ",\n  ".join(f"{json.dumps(k)}: {json.dumps(v)}" for k, v in values.items()) + "\n}"


def files() -> dict[str, str]:
    m = marks()
    points = [json.dumps({"name": p.name, "mm": p.mm, "error_mm": p.error_mm}) for p in m.points]
    return {
        "marks.json": f'{{"version": {VERSION}, "name": "{NAME}",\n"points": [\n  ' + ",\n  ".join(points) +
                      '\n],\n"zero": ' + _lines({key: {"mm": mm, "error_mm": error} for key, (mm, error) in m.zero.items()}) + "}\n",
        "shape.json": headshape.file_text(replace(headshape.from_marks(m), accepted_by_person=True)),
        "outward.json": '{"about": "INVENTED, for the simulated head only: no part of a head shape",\n"outward": ' +
                        _lines({name: outward for name, (_, _, outward) in POINTS.items()}) + "}\n",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--check", action="store_true", help="compare, write nothing")
    args = parser.parse_args(argv)
    good = True
    for name, text in files().items():
        path = FOLDER / name
        if args.check:
            same = path.exists() and path.read_text() == text
            good &= same
            print(f"{path.relative_to(ROOT)}: {'the same' if same else 'DIFFERS'}")
        else:
            FOLDER.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            print(f"wrote {path.relative_to(ROOT)}")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
