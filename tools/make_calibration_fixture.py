#!/usr/bin/env python3
"""Writes `tests/fixtures/calibration/example.json`, the calibration of a simulated rig of five cameras.

    python3 tools/make_calibration_fixture.py            # write it
    python3 tools/make_calibration_fixture.py --check    # say whether it is what the code makes now; exit 1 if not

**A FIXTURE, NOT A RIG: every place, lens, picture size, lens error and the screen below is ASSUMED.** The face cameras'
places, lenses and picture sizes are the head tracking design's §2 (3.45 um pixels, the front camera's joined two by two).
Where the body cameras stand is not settled anywhere: they are plainly placed here, 45 degrees to each side, 90 cm away
and 10 cm below the eyes, aimed at the chest. The lens errors, each picture's middle and the screen (a 27-inch one, 57 cm
from the eyes) are made up, each camera's its own, so that a mix-up of two numbers or two cameras shows.
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wl_xspectator import calibration  # noqa: E402

EXAMPLE = ROOT / "tests" / "fixtures" / "calibration" / "example.json"
MADE = "2026-12-24"
BETWEEN_THE_EYES = (0.0, 0.0, 0.0)
CHEST = (0.0, -250.0, 0.0)


def _around(degrees_left: float, degrees_up: float, mm: float) -> tuple[float, float, float]:
    """A place `mm` from between the eyes, so far to the animal's left of straight ahead, and so far up."""
    left, up = math.radians(degrees_left), math.radians(degrees_up)
    return mm * math.sin(left) * math.cos(up), mm * math.sin(up), mm * math.cos(left) * math.cos(up)


def _short(value) -> float:
    """12 decimals, so that every machine writes the same file; + 0.0 turns -0 into 0."""
    return round(float(value), 12) + 0.0


def _camera(role, place, aim, lens_mm, pixel_um, width, height, middle_off, lens_error, rms_px) -> calibration.Camera:
    """An upright camera at `place` that looks at `aim`. Its rows are its picture's right, its picture's down, and ahead."""
    ahead = np.subtract(aim, place)
    ahead = ahead / np.linalg.norm(ahead)
    right = np.cross(ahead, (0.0, 1.0, 0.0))
    right = right / np.linalg.norm(right)
    R = np.array([right, np.cross(ahead, right), ahead])
    f = lens_mm * 1000 / pixel_um
    return calibration.Camera(
        role, "", width, height, round(f, 3), round(f * 1.0005, 3), (width - 1) / 2 + middle_off[0],
        (height - 1) / 2 + middle_off[1], *lens_error, tuple(tuple(_short(v) for v in row) for row in R),
        tuple(_short(v) for v in -R @ np.array(place)), rms_px)


def example() -> calibration.Calibration:
    face, half = BETWEEN_THE_EYES, math.sqrt(0.5) * 900
    cameras = (
        _camera("face_left", _around(60, 0, 400), face, 12.0, 3.45, 1520, 1520, (6.5, -4.0), (-0.11, 0.06, 2e-4, -3e-4, 0.0), 0.21),
        _camera("face_right", _around(-60, 0, 400), face, 12.0, 3.45, 1520, 1520, (-9.0, 3.5), (-0.10, 0.05, -1e-4, 2e-4, 0.0), 0.23),
        _camera("body_left", (half, -100.0, half), CHEST, 8.5, 3.45, 1920, 1200, (11.0, 7.5), (-0.15, 0.09, 3e-4, 1e-4, -0.01), 0.27),
        _camera("body_right", (-half, -100.0, half), CHEST, 8.5, 3.45, 1920, 1200, (-7.0, -12.5), (-0.14, 0.08, -2e-4, -4e-4, -0.02), 0.26),
        _camera("face_front", _around(0, 25, 600), face, 25.0, 6.9, 1224, 1024, (3.0, 5.5), (-0.05, 0.02, 1e-4, 1e-4, 0.0), 0.18),
    )
    x, y, z = 298.8, 168.1, 570.0  # half its width and half its height; how far
    # The frame's own errors: near what four marks held to 1 mm and half a degree give, each made up a little different.
    return calibration.Calibration(MADE, cameras, ((x, y, z), (-x, y, z), (-x, -y, z), (x, -y, z)), (0.5, 0.6, 0.55), (0.25, 0.3, 0.2))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--check", action="store_true", help="compare, write nothing")
    args = parser.parse_args(argv)
    made = calibration.file_text(example())
    if args.check:
        same = EXAMPLE.exists() and EXAMPLE.read_text() == made
        print(f"{EXAMPLE.relative_to(ROOT)}: {'the same' if same else 'DIFFERS'}")
        return 0 if same else 1
    EXAMPLE.parent.mkdir(parents=True, exist_ok=True)
    EXAMPLE.write_text(made)
    print(f"wrote {EXAMPLE.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
