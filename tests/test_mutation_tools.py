"""The mutation tools see every module of the package, those in a folder of it too. Only their lists: no mutation runs."""

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ON_DISK = {p.relative_to(ROOT / "wl_xspectator").with_suffix("").as_posix() for p in (ROOT / "wl_xspectator").rglob("*.py")}


@pytest.fixture(scope="module", params=["mutation_gate", "mutate"])
def tool(request):
    name = f"{request.param}_under_test"
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{request.param}.py")
    module = sys.modules[name] = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        spec.loader.exec_module(module)
        yield request.param, module
    finally:
        sys.path.remove(str(ROOT / "tools"))
        del sys.modules[name]


def test_every_module_is_seen(tool):
    name, module = tool
    assert "page/store" in ON_DISK
    if name == "mutate":
        assert {p.relative_to(ROOT / "wl_xspectator").with_suffix("").as_posix() for p in module.modules_of(ROOT)} == ON_DISK
        return
    assert module.declared_modules() == ON_DISK
    assert module.undeclared() == set(), "each is to be named in RETURNS, or in EXEMPT with a reason"
    assert not (set(module.RETURNS) | set(module.EXEMPT)) - ON_DISK
    for each in module.RETURNS:
        module.module_functions(each)  # it finds the file


def test_a_change_selects_its_module(tool):
    name, module = tool
    if name == "mutate":
        return
    for path, want in (("wl_xspectator/page/store.py", ["page/store"]), ("tests/test_page_store.py", ["page/store"]),
                       ("wl_xspectator/page/__init__.py", ["page/__init__"]), ("wl_xspectator/__init__.py", []),
                       ("wl_xspectator/rig.py", ["rig"]), ("tests/test_message.py", ["message"]),
                       ("tests/test_mockups.py", [])):
        assert module.select([path], changed_only=True)[0] == want, path
    assert module.test_file("page/store") == "tests/test_page_store.py" and module.test_file("rig") == "tests/test_rig.py"
