#!/usr/bin/env python3
"""Turns a folder of 8-bit PGM images into one camera's `XSFR` file, for the program's footage player.

    python3 tools/make_footage.py --from DIR --slot N --camera FILE --to FILE [--seconds S] [--from-rate HZ]

- **The images:** every `*.pgm` in DIR, in the order of their names (so number them with leading zeros), binary
  (`P5`), 8 bits (a `maxval` under 256, scaled to 255). Any size: each is cropped to the camera's shape, centered and by
  whole pixels, then area-averaged to the camera file's size. Other files in DIR are passed over.
- **The rate:** the images were taken at `--from-rate` a second (the camera's own rate if left out). The file has one
  record per trigger at the camera's rate, each the newest image at that trigger's time; `--seconds` keeps that many
  seconds from the start, and asking for more than the footage holds is refused.
- **Each record** is as a camera that counts every trigger would make it (`docs/contracts/frame-record.md`): frame
  number, pulse and trigger count k, `camera_ns` k / rate in ns, the camera file's exposure, the barcode unknown and no
  line read, arrival unknown.

A tool for tests and stage 0 (the design's §9: "any 2 MP mono footage scaled to 100/s"); never in a session.
"""

from __future__ import annotations

import argparse
import math
import re
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wl_xspectator import frames, rig  # noqa: E402


class FootageError(ValueError):
    """Footage, or a request, that cannot be made into a file. The message names what."""


def read_pgm(path: Path) -> np.ndarray:
    """A binary 8-bit PGM as a height x width uint8 image, its values scaled to 255."""
    data = path.read_bytes()
    tokens, at = [], 0
    while len(tokens) < 4:
        found = re.compile(rb"\s*(?:#[^\n]*\n\s*)*(\S+)").match(data, at)
        if not found:
            raise FootageError(f"{path}: its header is cut short")
        tokens.append(found[1])
        at = found.end()
    magic, width, height, maxval = tokens
    if magic != b"P5":
        raise FootageError(f"{path}: not a binary PGM (P5), but {magic.decode(errors='replace')}")
    try:
        width, height, maxval = int(width), int(height), int(maxval)
    except ValueError:
        raise FootageError(f"{path}: its size or maxval is not a whole number") from None
    if not 0 < maxval < 256:
        raise FootageError(f"{path}: not 8 bits: maxval {maxval}")
    pixels = data[at + 1:at + 1 + width * height]  # one whitespace byte ends the header
    if width <= 0 or height <= 0 or len(pixels) != width * height:
        raise FootageError(f"{path}: {len(pixels)} bytes of pixels, not {width} x {height}")
    image = np.frombuffer(pixels, np.uint8).reshape(height, width)
    return image if maxval == 255 else np.floor(image * (255 / maxval) + 0.5).astype(np.uint8)


def _weights(n_out: int, n_in: int) -> np.ndarray:
    """(n_out, n_in): how much of each source pixel falls in each output pixel, each row summing to 1."""
    step = n_in / n_out
    starts = np.arange(n_out)[:, None] * step
    j = np.arange(n_in)[None, :]
    overlap = np.clip(np.minimum(starts + step, j + 1) - np.maximum(starts, j), 0, None)
    return overlap / step


def scaled(image: np.ndarray, width: int, height: int) -> np.ndarray:
    """`image` cropped to the shape of `width` x `height`, centered and by whole pixels, then area-averaged to it."""
    h0, w0 = image.shape
    if w0 * height > h0 * width:  # wider than the camera: lose the sides
        keep = max(1, round(h0 * width / height))
        image = image[:, (w0 - keep) // 2:(w0 - keep) // 2 + keep]
    elif w0 * height < h0 * width:  # taller: lose the top and bottom
        keep = max(1, round(w0 * height / width))
        image = image[(h0 - keep) // 2:(h0 - keep) // 2 + keep, :]
    h0, w0 = image.shape
    out = _weights(height, h0) @ image.astype(np.float64) @ _weights(width, w0).T
    return np.clip(np.floor(out + 0.5), 0, 255).astype(np.uint8)


def make(source: Path, slot: int, camera_path: Path, to: Path, seconds: float | None = None,
         from_rate: float | None = None) -> int:
    """Write the file; returns how many records."""
    if slot not in range(frames.SLOTS):
        raise FootageError(f"--slot {slot}: a rig's slots are 0 to {frames.SLOTS - 1}")
    camera = rig.load_camera(camera_path)
    if (camera.bits, camera.pixel_format) != (8, "mono8"):
        raise FootageError(f"{camera_path}: footage of 8-bit PGMs makes mono8 records, and this camera sends "
                           f"{camera.bits} bits as {camera.pixel_format}")
    images = sorted(p for p in Path(source).iterdir() if p.is_file() and p.suffix.lower() == ".pgm")
    if not images:
        raise FootageError(f"{source}: no .pgm images")
    rate = camera.rate_hz
    from_rate = rate if from_rate is None else from_rate
    if not (math.isfinite(from_rate) and from_rate > 0):
        raise FootageError(f"--from-rate {from_rate}: not above 0")
    held = math.floor(len(images) * rate / from_rate + 1e-9)  # the triggers the footage covers
    wanted = held if seconds is None else round(seconds * rate)
    if wanted < 1 or wanted > held:
        raise FootageError(f"{source}: asked for {seconds:g} s, and it has {len(images) / from_rate:g} s of footage "
                           f"at {from_rate:g} images a second" if seconds is not None else
                           f"{source}: less than one trigger of footage")

    cache: dict[int, bytes] = {}

    def records():
        for k in range(wanted):
            index = math.floor(k * from_rate / rate + 1e-9)
            if index not in cache:
                cache.clear()
                cache[index] = scaled(read_pgm(images[index]), camera.width_px, camera.height_px).tobytes()
            yield frames.Record(slot=slot, barcode=frames.Barcode.UNKNOWN, frame=k, pulse=k,
                                camera_ns=round(k * 1e9 / rate), exposure_ns=round(camera.exposure_ms * 1e6),
                                width=camera.width_px, height=camera.height_px, arrived_ns=0, pixels=cache[index],
                                triggers=k)

    return frames.write(to, slot, records())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--from", dest="source", type=Path, required=True, help="the folder of PGM images")
    parser.add_argument("--slot", type=int, required=True, help="the camera's slot, 0 to 4")
    parser.add_argument("--camera", type=Path, required=True, help="the camera's file: its size, rate and exposure")
    parser.add_argument("--to", type=Path, required=True, help="the XSFR file to write")
    parser.add_argument("--seconds", type=float, help="how many seconds to keep; all of it if left out")
    parser.add_argument("--from-rate", type=float, help="the images' own rate a second; the camera's if left out")
    args = parser.parse_args(argv)
    try:
        count = make(args.source, args.slot, args.camera, args.to, args.seconds, args.from_rate)
    except (FootageError, rig.RigError, frames.FormatError) as e:
        print(f"make_footage: {e}", file=sys.stderr)
        return 2
    print(f"{count} records to {args.to}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
