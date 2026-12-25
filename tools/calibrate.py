#!/usr/bin/env python3
"""Makes the rig's calibration file from pictures of a printed board, and checks one. docs/calibrating.md says how to take
the pictures. Needs the extra `calibrate` (OpenCV).

    python3 tools/calibrate.py <pictures> <board.toml> <rig.toml> --out <file>   # make one, and its record <file>.made.json
    python3 tools/calibrate.py --check <pictures> <file> [--board <board.toml>]  # how far off it is now; changes nothing
    python3 tools/calibrate.py --draw <board.toml> --out <picture.png>           # the board, to print

`<pictures>` holds a folder for each camera's slot, 0 to 4, with one gray .png or .pgm a moment, the same name in each.
Exit: 0 done, or the calibration still fits; 1 it does not fit, or a camera could not be checked; 2 refused, and why.
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wl_xspectator import calibrate as c  # noqa: E402
from wl_xspectator.calibration import LENS  # noqa: E402
from wl_xspectator.rig import RigError, load_rig  # noqa: E402


def _make(folder, board, rig, out) -> int:
    made = c.make(folder, board, load_rig(rig), out)
    print(f"wrote {out} (calibration {made.calibration.id}) and {c.record_path(out)}\n"
          "Each number with one standard deviation of its error; places in the rig's frame, mm:")
    for camera, e, n, corners, far in zip(made.calibration.cameras, made.errors, made.pictures, made.corners, made.far):
        place = ", ".join(f"{v:.1f} +- {s:.1f}" for v, s in zip(camera.center(), e.place_mm))
        lens = ", ".join(f"{key} {getattr(camera, key):.{d}f} +- {s:.{d}f}"
                         for key, s, d in zip(LENS, e.lens, (1, 1, 1, 1, 3, 3, 5, 5, 3)))
        print(f"{camera.role}: {camera.rms_px:.2f} px left over, {corners} corners in {n} pictures, {far} of them counted less\n"
              f"  at ({place}), its direction +- {max(e.turn_deg):.2f} degrees\n  {lens}")
    mm, deg = (" / ".join(f"{v:.2f}" for v in e) for e in (made.calibration.place_error_mm, made.calibration.direction_error_deg))
    print(f"A head at the usual place is off by the same in every set, one standard deviation along or about x / y / z: {mm} mm, "
          f"{deg} degrees")
    square = c.load_board(board).square_mm
    print(f"By the marked places a square of the print measures {square * made.scale:.2f} +- {square * made.scale_error:.2f} mm; the "
          f"board's file says {square:g}, and every length rests on that.")
    return 0


def _check(folder, file, board) -> int:
    found, now = c.check(folder, file, board)
    for slot, (camera, off) in enumerate(zip(found.cameras, now.off_px)):
        if off is None:
            print(f"{camera.role}: NOT CHECKED, it shares the board with no other camera")
        elif math.isinf(off):
            print(f"{camera.role}: FITS NOWHERE: " + ("it was moved far, or its pictures are another camera's" if slot in now.moved
                                                      else "the cameras' pictures contradict each other"))
        elif slot in now.moved:
            print(f"{camera.role}: {off:.1f} px off. IT MOVED, by about {now.moved[slot].mm:.1f} mm and "
                  f"{now.moved[slot].deg:.2f} degrees")
        else:
            print(f"{camera.role}: {off:.2f} px off")
    if now.fits:
        print("The calibration fits. All cameras moved together, or a moved screen, would not show here.")
    elif not now.told:
        print("The cameras no longer fit together, and these pictures cannot say which one moved. Calibrate again.")
    elif now.moved:
        print("The calibration does not fit any more. Calibrate again.")
    else:
        print("The cameras that were checked fit. Take pictures in which the others share the board too.")
    return 0 if now.fits else 1


def _draw(board, out) -> int:
    import cv2
    if Path(out).exists():
        raise c.CalibrateError(f"{out}: is there already")
    if not (Path(out).suffix == ".png" and cv2.imwrite(str(out), c.drawn(c.load_board(board)))):
        raise c.CalibrateError(f"{out}: cannot be written as a .png")
    print(f"wrote {out}: print it, then measure a square and write what it measures into the board's file")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    what = parser.add_mutually_exclusive_group()
    what.add_argument("--check", action="store_true")
    what.add_argument("--draw", action="store_true")
    parser.add_argument("paths", nargs="+")
    parser.add_argument("--out")
    parser.add_argument("--board")
    args = parser.parse_args(argv)
    needs = 2 if args.check else 1 if args.draw else 3
    if len(args.paths) != needs or bool(args.out) == args.check or (args.board and not args.check):
        parser.error("not one of the three ways above")
    try:
        if args.check:
            return _check(*args.paths, args.board)
        return _draw(*args.paths, args.out) if args.draw else _make(*args.paths, args.out)
    except (c.CalibrateError, RigError) as no:
        print(f"refused: {no}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
