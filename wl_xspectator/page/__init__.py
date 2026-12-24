"""The behavior page's own program: rows and pictures for a browser, live and past, and nothing else.

`docs/contracts/page-server.md` is the contract. It runs beside the camera program, off the path from image to signal:
it may be slow or die without that program noticing. Run it with `python -m wl_xspectator.page`.

This module reads its config file. Every setting is required and none has a default; only a signal's label may be left
out. Every refusal names the file and the setting.
"""

from __future__ import annotations

import math
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

from wl_xspectator.pagemsg import PageTable


class SettingsError(ValueError):
    """A config the page program cannot run with. The message names the file and the setting."""


@dataclass(frozen=True)
class Label:
    label: str
    group: str


@dataclass(frozen=True)
class Settings:
    path: str
    bind: str
    port: int
    host_names: tuple[str, ...]  # lower case
    allow_origins: tuple[str, ...]
    keep_s: float
    keep_per_s: float
    past_within_ms: float
    gap_s: float
    live_after_s: float
    jpeg_quality: int
    display_floor: float
    most_connections: int
    signals: dict[str, Label]

    def check_labels(self, table: PageTable) -> None:
        """A label for a signal the table does not have is a mistake in the config, not something to drop quietly."""
        names = {signal.name for signal in table.signals}
        for name in self.signals:
            if name not in names:
                raise SettingsError(f"{self.path}: signal.{name}: the table has no signal of this name")


_KEYS = ("bind", "port", "host_names", "allow_origins", "keep_s", "keep_per_s", "past_within_ms", "gap_s",
         "live_after_s", "jpeg_quality", "display_floor", "most_connections")
# A host name as a request's Host holds it, its port left out; an origin as a request's Origin holds it.
_HOST_NAME = re.compile(r"\[[0-9A-Fa-f:.]+\]|[^\[\]:@/\s]+")
_ORIGIN = re.compile(r"https?://[^/\s]+")


def _text(value: object) -> bool:
    return isinstance(value, str) and value != ""


def _number(value: object) -> bool:
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:  # a whole number of hundreds of digits
        return False


def load_settings(path: str | Path) -> Settings:
    """Reads a config file (`page/example.toml` shows one). Raises `SettingsError`."""
    where = str(path)

    def fail(why: str):
        raise SettingsError(f"{where}: {why}")

    def keys_of(table: dict, keys: tuple[str, ...], prefix: str) -> None:
        for key in keys:
            if key not in table:
                fail(f"{prefix}missing: {key}")
        for key in table:
            if key not in keys:
                fail(f"{prefix}unknown: {key}")

    try:
        values = tomllib.loads(Path(path).read_bytes().decode())
    except (OSError, UnicodeDecodeError):
        fail("cannot be read")
    except tomllib.TOMLDecodeError as e:
        fail(f"is not TOML: {e}")
    signals = values.pop("signal", {})
    keys_of(values, _KEYS, "")

    if not _text(values["bind"]):
        fail("bind is not an address")
    if type(values["port"]) is not int or not 0 <= values["port"] <= 65535:
        fail("port is not a whole number from 0 to 65535")
    hosts, origins = values["host_names"], values["allow_origins"]
    if not isinstance(hosts, list) or not hosts or not all(_text(h) and _HOST_NAME.fullmatch(h) for h in hosts):
        fail("host_names is not a list of one or more names, each without a port")
    if not isinstance(origins, list) or not all(_text(o) and _ORIGIN.fullmatch(o) for o in origins):
        fail('allow_origins is not a list of origins, each as http://name:port with nothing after; "*" is not one')
    for key in ("keep_s", "keep_per_s", "past_within_ms", "gap_s", "live_after_s"):
        if not _number(values[key]) or values[key] <= 0:
            fail(f"{key} is not a number above 0")
    if type(values["jpeg_quality"]) is not int or not 1 <= values["jpeg_quality"] <= 100:
        fail("jpeg_quality is not a whole number from 1 to 100")
    if not _number(values["display_floor"]) or not 0 <= values["display_floor"] <= 1:
        fail("display_floor is not a number from 0 to 1")
    if type(values["most_connections"]) is not int or values["most_connections"] < 1:
        fail("most_connections is not a whole number above 0")

    if not isinstance(signals, dict):
        fail("signal is not a table of [signal.<name>]")
    labels = {}
    for name, entry in signals.items():
        if not isinstance(entry, dict):
            fail(f"signal.{name} is not a table")
        keys_of(entry, ("label", "group"), f"signal.{name}: ")
        if not _text(entry["label"]) or not _text(entry["group"]):
            fail(f"signal.{name}: label and group are text")
        labels[name] = Label(entry["label"], entry["group"])

    return Settings(
        where, values["bind"], values["port"], tuple(h.lower() for h in hosts), tuple(origins),
        values["keep_s"], values["keep_per_s"], values["past_within_ms"], values["gap_s"], values["live_after_s"],
        values["jpeg_quality"], values["display_floor"], values["most_connections"], labels,
    )
