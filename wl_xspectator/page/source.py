"""Where the page program's messages and pictures come from.

A `Source` is any iterator of page messages (`bytes`) and `Picture`s, in the order they happened. Until the camera
program exists there is one: a folder a simulated session wrote (`write_folder`), played at its own pace
(`FolderSource`). The folder is this program's own, not a contract with anyone:

- `messages.jsonl`: one page message a line (a message holds no newline);
- `pictures.jsonl`: one line a picture, everything but its pixels;
- `pictures.gray`: the pixels, one picture after another, `width * height` bytes each.
"""

from __future__ import annotations

import heapq
import json
import math
import time
from pathlib import Path
from typing import Iterable, Iterator

from wl_xspectator.page.store import Picture
from wl_xspectator.pagemsg import PageFormatError, PageStep, unpack

Source = Iterator  # of bytes | Picture

MESSAGES, PICTURES, PIXELS = "messages.jsonl", "pictures.jsonl", "pictures.gray"
_HEADER = ("slot", "set", "lab_us", "width", "height", "scale", "keypoints")


class FolderError(ValueError):
    """A folder that cannot be played. The message names the file."""


def write_folder(path: str | Path, messages: Iterable[bytes], pictures: Iterable[Picture]) -> None:
    """Writes a session for `FolderSource`. Each of the two is in its own time order."""
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    with open(path / MESSAGES, "wb") as out:
        for message in messages:
            if b"\n" in message:
                raise FolderError(f"{path / MESSAGES}: a message holds a newline")
            out.write(message + b"\n")
    with open(path / PICTURES, "w", encoding="ascii") as out, open(path / PIXELS, "wb") as pixels:
        for picture in pictures:
            header = {key: getattr(picture, key) for key in _HEADER}
            header["keypoints"] = [[v if v is None or math.isfinite(v) else None for v in p] for p in picture.keypoints]
            out.write(json.dumps(header, allow_nan=False) + "\n")
            pixels.write(picture.gray)


class FolderSource:
    """The folder's messages and pictures merged by lab time, `speed` times as fast as they happened (inf: no waiting).

    A message or picture with no lab time of its own (a table, an unknown one) keeps its place after the one before it.
    """

    def __init__(self, path: str | Path, speed: float):
        if not speed > 0:
            raise ValueError(f"speed is {speed}; above 0")
        self.path, self.speed = Path(path), speed
        for name in (MESSAGES, PICTURES, PIXELS):
            if not (self.path / name).is_file():
                raise FolderError(f"{self.path / name}: not there")

    def messages(self) -> Iterator[bytes]:
        with open(self.path / MESSAGES, "rb") as lines:
            for line in lines:
                yield line.rstrip(b"\n")

    def _timed_messages(self) -> Iterator[tuple[int, bytes]]:
        at = 0
        for message in self.messages():
            try:
                read = unpack(message)
            except PageFormatError:
                read = None  # passed on as it is: the store counts it
            if isinstance(read, PageStep) and read.lab_us:
                at = read.lab_us
            yield at, message

    def _timed_pictures(self) -> Iterator[tuple[int, Picture]]:
        at = 0
        with open(self.path / PICTURES, "rb") as lines, open(self.path / PIXELS, "rb") as pixels:
            for number, line in enumerate(lines, 1):
                try:
                    header = json.loads(line)
                    values = {key: header[key] for key in _HEADER}
                    values["keypoints"] = tuple(tuple(p) for p in values["keypoints"])
                    size = values["width"] * values["height"]
                    gray = pixels.read(size)
                    at = values["lab_us"] or at
                    if len(gray) != size:
                        raise ValueError("pixels missing")
                except (ValueError, KeyError, TypeError, OverflowError):
                    raise FolderError(f"{self.path / PICTURES}: line {number} cannot be read") from None
                yield at, Picture(gray=gray, **values)

    def __iter__(self):
        started = None  # (this computer's clock, the folder's) at the first timed item
        for at, item in heapq.merge(self._timed_messages(), self._timed_pictures(), key=lambda pair: pair[0]):
            if at and math.isfinite(self.speed):
                if started is None:
                    started = time.monotonic(), at
                wait = started[0] + (at - started[1]) / 1e6 / self.speed - time.monotonic()
                if wait > 0:
                    time.sleep(wait)
            yield item
