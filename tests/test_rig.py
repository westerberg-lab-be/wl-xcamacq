"""The camera and rig files, read in Python (`wl_xspectator/rig.py`). The C++ reading, `load_rig`, is the plan's Task 3b's
and refuses the same files with the same names (`tests/cpp/rig_test.cpp`)."""

from __future__ import annotations

import math
import re
from pathlib import Path

import pytest

from wl_xspectator import rig

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE_CAMERA = ROOT / "cameras" / "example.toml"
SMALL_CAMERA = ROOT / "tests" / "fixtures" / "cameras" / "small.toml"
EXAMPLE_RIG = ROOT / "rig" / "example.toml"
SMALL_RIG = ROOT / "tests" / "fixtures" / "rig" / "small.toml"


def test_the_example_files_read_as_written():
    camera = rig.load_camera(EXAMPLE_CAMERA)
    assert (camera.name, camera.width_px, camera.height_px, camera.rate_hz, camera.exposure_ms) == (
        "example", 1920, 1200, 100.0, 2.0)
    assert (camera.bits, camera.pixel_format, camera.qe_940, camera.barcode_line, camera.image_delay_ms) == (
        8, "mono8", 0.13, 2, None)
    assert (camera.pixel_um, camera.read_noise_e, camera.well_e, camera.dn_per_e) == (9.0, 4.7, 19557.0, 0.1)
    loaded = rig.load_rig(EXAMPLE_RIG)
    assert [(s.slot, s.role, s.serial) for s in loaded.slots] == [
        (0, "face_left", ""), (1, "face_right", ""), (2, "body_left", ""), (3, "body_right", ""),
        (4, "face_front", "")]
    assert all(s.camera == camera for s in loaded.slots)
    assert [(p.name, p.slots) for p in loaded.pairs] == [("face", (0, 1)), ("body", (2, 3))]


def test_the_small_camera_differs_from_the_example_only_in_size():
    small, example = rig.load_camera(SMALL_CAMERA), rig.load_camera(EXAMPLE_CAMERA)
    assert (small.width_px, small.height_px) == (192, 120)
    sizeless = {"name", "width_px", "height_px"}
    assert {k: v for k, v in vars(small).items() if k not in sizeless} == {
        k: v for k, v in vars(example).items() if k not in sizeless}
    assert {s.camera for s in rig.load_rig(SMALL_RIG).slots} == {small}


def _camera_file(tmp_path: Path, drop: str = "", **set_to: str) -> Path:
    lines = []
    for line in EXAMPLE_CAMERA.read_text().splitlines():
        key = line.split("=", 1)[0].strip() if "=" in line and not line.startswith("#") else ""
        if key == drop:
            continue
        lines.append(f"{key} = {set_to.pop(key)}" if key in set_to else line)
    lines += [f"{k} = {v}" for k, v in set_to.items()]
    path = tmp_path / "camera.toml"
    path.write_text("\n".join(lines) + "\n")
    return path


@pytest.mark.parametrize("key", ["name", "width_px", "height_px", "rate_hz", "exposure_ms", "bits", "pixel_format",
                                 "pixel_um", "read_noise_e", "well_e", "dn_per_e", "qe_940", "barcode_line"])
def test_a_missing_key_in_a_camera_file_is_named(tmp_path, key):
    path = _camera_file(tmp_path, drop=key)
    with pytest.raises(rig.RigError, match=re.escape(f"{path}: missing: {key}")):
        rig.load_camera(path)


@pytest.mark.parametrize(("key", "value", "says"), [
    ("width_px", "0", "width_px is not above 0"), ("width_px", "19.5", "width_px is not a whole number"),
    ("rate_hz", '"fast"', "rate_hz is not a number"), ("exposure_ms", "-1.0", "exposure_ms is not above 0"),
    ("exposure_ms", "nan", "exposure_ms is not above 0"), ("name", "3", "name is not text"),
    ("pixel_format", '"rgb8"', "pixel_format is not mono8, mono10p, mono12p or mono16"),
    ("bits", "10", "bits = 10 cannot be sent as mono8"), ("qe_940", "1.5", "qe_940 is not above 0 and at most 1"),
    ("barcode_line", "16", "barcode_line is not a line from 0 to 15"), ("barcode_line", "true", "barcode_line is not"),
    ("width_px", "65536", "width_px is above 65535"),
    ("image_delay_ms", "[2.0, 1.0]", "image_delay_ms is not two numbers of ms, at least and at most"),
    ("image_dalay_ms", "[1.0, 2.0]", "unknown: image_dalay_ms"),
])
def test_a_wrong_value_in_a_camera_file_is_named(tmp_path, key, value, says):
    path = _camera_file(tmp_path, **{key: value})
    with pytest.raises(rig.RigError, match=re.escape(f"{path}: {says}")):
        rig.load_camera(path)


def test_the_image_delay_is_optional_and_read_when_given(tmp_path):
    assert rig.load_camera(_camera_file(tmp_path, image_delay_ms="[0.5, 1.5]")).image_delay_ms == (0.5, 1.5)
    assert rig.load_camera(_camera_file(tmp_path, barcode_line="0")).barcode_line == 0


def _rig_file(tmp_path: Path, text: str) -> Path:
    (tmp_path / "cameras").mkdir(exist_ok=True)
    (tmp_path / "cameras" / "c.toml").write_text(EXAMPLE_CAMERA.read_text())
    (tmp_path / "rig").mkdir(exist_ok=True)
    path = tmp_path / "rig" / "r.toml"
    path.write_text(text)
    return path


def _cameras(override: dict | None = None) -> str:
    rows = []
    for slot, role in enumerate(("face_left", "face_right", "body_left", "body_right", "face_front")):
        fields = {"slot": str(slot), "role": f'"{role}"', "file": '"../cameras/c.toml"', "serial": '""'}
        fields.update((override or {}).get(slot, {}))
        rows.append("[[camera]]\n" + "".join(f"{k} = {v}\n" for k, v in fields.items() if v is not None))
    return "\n".join(rows)


PAIRS = '[[pair]]\nname = "face"\nslots = [0, 1]\n\n[[pair]]\nname = "body"\nslots = [2, 3]\n'


def test_a_rig_file_names_its_cameras_relative_to_itself(tmp_path):
    loaded = rig.load_rig(_rig_file(tmp_path, _cameras() + PAIRS))
    assert loaded.slots[3].file == (tmp_path / "cameras" / "c.toml").resolve()
    assert loaded.slots[3].camera.width_px == 1920


@pytest.mark.parametrize(("text", "says"), [
    (_cameras({2: {"serial": None}}) + PAIRS, "camera[2]: missing: serial"),
    (_cameras({2: {"role": '"face_left"'}}) + PAIRS, "camera[2]: role face_left is another camera's too"),
    (_cameras({2: {"role": '"tail"'}}) + PAIRS, "camera[2]: role is not face_left, face_right, body_left, body_right or face_front"),
    (_cameras({2: {"slot": "0"}}) + PAIRS, "camera[2]: slot 0 is another camera's too"),
    (_cameras({2: {"slot": "5"}}) + PAIRS, "camera[2]: slot is not 0 to 4"),
    (_cameras({2: {"file": '"../cameras/none.toml"'}}) + PAIRS, "none.toml: cannot be read"),
    (_cameras({2: {"lens": '"x"'}}) + PAIRS, "camera[2]: unknown: lens"),
    (_cameras().split("\n[[camera]]", 1)[0] + PAIRS, "5 [[camera]], not 1"),
    (_cameras() + '[[pair]]\nname = "face"\nslots = [0, 0]\n', "pair[0]: slots are not two different slots"),
    (_cameras() + '[[pair]]\nname = "face"\nslots = [0, 7]\n', "pair[0]: slots are not two different slots"),
    (_cameras() + PAIRS + '[[pair]]\nname = "more"\nslots = [0, 2]\n', "at most 2 [[pair]], not 3"),
    (_cameras() + PAIRS.replace('"body"', '"face"'), "pair[1]: name face is another pair's too"),
    (_cameras() + PAIRS.replace("slots = [2, 3]", ""), "pair[1]: missing: slots"),
    (_cameras() + PAIRS + "lamp = 3\n", "unknown: lamp"),
    ("[[camera\n", "is not TOML"),
])
def test_a_wrong_rig_file_is_named(tmp_path, text, says):
    path = _rig_file(tmp_path, text)
    with pytest.raises(rig.RigError, match=re.escape(says)) as error:
        rig.load_rig(path)
    assert str(error.value).startswith(str(path)) or "none.toml" in says


def test_no_value_is_left_unread():
    """Every field of the camera's facts comes from the file: none is a default the file did not state."""
    camera = rig.load_camera(SMALL_CAMERA)
    assert all(v is not None and not (isinstance(v, float) and math.isnan(v))
               for k, v in vars(camera).items() if k != "image_delay_ms")
