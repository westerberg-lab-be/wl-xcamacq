"""The repository's own facts: one version, a true manifest, nothing private.

The repository is public, so `test_no_file_holds_a_home_path_or_an_address` is the last check before a push, not a
style rule. It reads the working tree, tracked or about to be. Names of people and machines are not caught here; they
are the writer's to catch.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import wl_xspectator

ROOT = Path(__file__).resolve().parent.parent

HOME_PATH = re.compile(r"/(?:Users|home)/[A-Za-z0-9_.-]+")
ADDRESS = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
#: The lab's old navies, split so that this file does not hold them itself.
RETIRED = ("#050" "C19", "#0D1" "B33")


def _files() -> list[Path]:
    """Every file git tracks or would add: what a push can publish."""
    listed = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        cwd=ROOT, check=True, capture_output=True,
    ).stdout.decode()
    return [ROOT / name for name in listed.split("\0") if name and (ROOT / name).is_file()]


def _matches(pattern: re.Pattern) -> list[tuple[str, str]]:
    found = []
    for path in _files():
        text = path.read_bytes().decode("utf-8", "replace")
        found += [(str(path.relative_to(ROOT)), m.group()) for m in pattern.finditer(text)]
    return found


def _manifest(key: str) -> str:
    """A top-level scalar of wl.yaml. Read by hand: two keys do not need a YAML library."""
    found = re.search(rf"^{key}:\s*(\S+)\s*$", (ROOT / "wl.yaml").read_text(), re.M)
    assert found, key
    return found[1]


def test_the_python_and_cpp_versions_are_one():
    declared = re.search(r"^project\(wl_xspectator VERSION (\S+)", (ROOT / "CMakeLists.txt").read_text(), re.M)
    assert declared and declared[1] == wl_xspectator.__version__


def test_the_manifest_names_this_package():
    assert (_manifest("slug"), _manifest("visibility")) == ("wl-xspectator", "public")


def test_the_file_list_is_not_empty():
    """The checks below pass on an empty list, so this one may not."""
    assert ROOT / "wl.yaml" in _files()
    assert ROOT / "tests" / "golden" / "message-v2" / "largest.bin" in _files()


def test_no_file_holds_a_home_path_or_an_address():
    assert _matches(HOME_PATH) == []
    assert _matches(ADDRESS) == []


def test_no_file_holds_a_retired_navy():
    assert _matches(re.compile("|".join(RETIRED), re.I)) == []


def test_the_patterns_catch_what_they_are_for():
    """A pattern that matches nothing proves nothing. The samples are split, as the navies are."""
    assert HOME_PATH.search("see /Us" "ers/someone/GitHub") and HOME_PATH.search("/ho" "me/someone/x")
    assert ADDRESS.search("write to someone" "@example.org") and not ADDRESS.search("wl-manifest.git@eadd902")
    assert re.search("|".join(RETIRED), "color: " + RETIRED[0].lower(), re.I)
