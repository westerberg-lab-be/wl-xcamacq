"""Pose's reference reading in numpy: the judge of the C++ (`include/xspectator/pose.hpp`).

The model folder (`docs/contracts/model-folder.md`) is read by `load_model`. `preprocess` turns one 8-bit mono frame into
the network's input and `keypoints` turns one frame's heatmaps and location refinements into keypoints in the frame's
own pixels, each as DeepLabCut 3 does it, as read from its source (the contract cites the files). Never in a session.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from wl_xspectator import message
from wl_xspectator.message import MAX_KEYPOINTS, MAX_MODEL_BYTES, MAX_NAME_BYTES, SLOTS

#: The fields of model.json, in the contract's order; nothing else may be in it.
FIELDS = (
    "name", "version", "animal", "starting_model", "dlc_version", "backbone", "onnx_from", "input_width",
    "input_height", "channels", "mean", "std", "stride", "locref_scale", "apply_sigmoid", "clip_scores",
    "heatmap_width", "heatmap_height", "bodyparts", "slots",
)
ONNX_FROM = ("torch.onnx", "deeplabcut")
MAX_SIDE = 8192  # pixels or heatmap cells a side: a guard against a misread number, not a camera's
BATCH = SLOTS  # one set's frames


class PoseError(ValueError):
    """A model folder that cannot be used. `field` names what was wrong."""

    def __init__(self, message: str, field: str = ""):
        super().__init__(message)
        self.field = field


@dataclass(frozen=True)
class Slot:
    role: str
    names: tuple[str, ...]
    channels: tuple[int, ...]  # each name's heatmap channel in `bodyparts`


@dataclass(frozen=True)
class ModelFacts:
    name: str
    version: str
    animal: str
    starting_model: str
    dlc_version: str
    backbone: str
    onnx_from: str
    input_width: int
    input_height: int
    channels: int
    mean: tuple[float, ...]
    std: tuple[float, ...]
    stride: float
    locref_scale: float
    apply_sigmoid: bool
    clip_scores: bool
    heatmap_width: int
    heatmap_height: int
    bodyparts: tuple[str, ...]
    slots: tuple[Slot, ...]

    @property
    def model(self) -> str:
        """The message table's `model`."""
        return f"{self.name}@{self.version}"

    def offset(self, slot: int) -> int:
        return sum(len(s.names) for s in self.slots[:slot])

    @property
    def keypoints(self) -> int:
        return sum(len(s.names) for s in self.slots)


def _refuse(file: str, field: str, why: str):
    raise PoseError(f"{file}: field '{field}' {why}", field)


def _text(file, j, key, field, most):
    if not isinstance(j, dict) or key not in j:
        _refuse(file, field, "is missing")
    return _text_of(file, j[key], field, most)


def _text_of(file, v, field, most):
    if not isinstance(v, str):
        _refuse(file, field, "must be a string")
    if not v:
        _refuse(file, field, "must not be empty")
    if len(v.encode()) > most:
        _refuse(file, field, f"is longer than {most} bytes")
    if any(ord(c) < 0x20 or ord(c) == 0x7F for c in v):
        _refuse(file, field, "holds a control character")
    return v


def _whole(file, j, key, least, most):
    if key not in j:
        _refuse(file, key, "is missing")
    v = j[key]
    if type(v) is not int:
        _refuse(file, key, "must be a whole number")
    if not least <= v <= most:
        _refuse(file, key, f"must be from {least} to {most}")
    return v


def _number(v) -> bool:
    return type(v) in (int, float)


def _positive(file, j, key):
    if key not in j:
        _refuse(file, key, "is missing")
    v = j[key]
    if not _number(v):
        _refuse(file, key, "must be a number")
    if not math.isfinite(v) or v <= 0:
        _refuse(file, key, "must be a finite number above 0")
    return float(v)


def _flag(file, j, key):
    if key not in j:
        _refuse(file, key, "is missing")
    if type(j[key]) is not bool:
        _refuse(file, key, "must be true or false")
    return j[key]


def _per_channel(file, j, key, channels, above_zero):
    if key not in j:
        _refuse(file, key, "is missing")
    v = j[key]
    if not isinstance(v, list) or len(v) != channels:
        _refuse(file, key, f"must be a list of {channels} numbers, one per channel")
    for e in v:
        if not _number(e):
            _refuse(file, key, "must hold numbers only")
        if not math.isfinite(e) or (above_zero and e <= 0):
            _refuse(file, key, "must be above 0" if above_zero else "must be finite")
    return tuple(float(np.float32(e)) for e in v)


def _names(file, j, key, field, most):
    if not isinstance(j, dict) or key not in j:
        _refuse(file, field, "is missing")
    v = j[key]
    if not isinstance(v, list):
        _refuse(file, field, "must be a list of names")
    if len(v) > most:
        _refuse(file, field, f"holds more than {most} names")
    out = []
    for i, e in enumerate(v):
        name = _text_of(file, e, f"{field}[{i}]", MAX_NAME_BYTES)
        if name in out:
            _refuse(file, field, f"names '{name}' twice")
        out.append(name)
    return tuple(out)


def load_model(folder) -> ModelFacts:
    """Reads `folder/model.json`; raises PoseError naming the field that is missing or wrong."""
    path = Path(folder) / "model.json"
    file = str(path)
    try:
        j = json.loads(path.read_bytes())
    except (OSError, ValueError) as e:
        raise PoseError(f"{file}: cannot be read as JSON ({e})", "model.json") from None
    if not isinstance(j, dict):
        raise PoseError(f"{file}: is not a JSON object", "model.json")
    for key in j:
        if key not in FIELDS:
            _refuse(file, key, "is not a field of the model folder's contract")

    name = _text(file, j, "name", "name", MAX_MODEL_BYTES)
    version = _text(file, j, "version", "version", MAX_MODEL_BYTES)
    if len(f"{name}@{version}".encode()) > MAX_MODEL_BYTES:
        _refuse(file, "version", f'makes "<name>@<version>" longer than {MAX_MODEL_BYTES} bytes')
    animal = _text(file, j, "animal", "animal", 64)
    starting_model = _text(file, j, "starting_model", "starting_model", 256)
    dlc_version = _text(file, j, "dlc_version", "dlc_version", 64)
    backbone = _text(file, j, "backbone", "backbone", 128)
    onnx_from = _text(file, j, "onnx_from", "onnx_from", 64)
    if onnx_from not in ONNX_FROM:
        _refuse(file, "onnx_from", 'must be "torch.onnx" or "deeplabcut"')
    input_width = _whole(file, j, "input_width", 1, MAX_SIDE)
    input_height = _whole(file, j, "input_height", 1, MAX_SIDE)
    channels = _whole(file, j, "channels", 1, 3)
    if channels == 2:
        _refuse(file, "channels", "must be 1 or 3")
    mean = _per_channel(file, j, "mean", channels, False)
    std = _per_channel(file, j, "std", channels, True)
    stride = _positive(file, j, "stride")
    locref_scale = _positive(file, j, "locref_scale")
    apply_sigmoid = _flag(file, j, "apply_sigmoid")
    clip_scores = _flag(file, j, "clip_scores")
    if not apply_sigmoid and not clip_scores:
        _refuse(file, "clip_scores", "must be true when apply_sigmoid is false: a likelihood is sent from 0 to 1")
    heatmap_width = _whole(file, j, "heatmap_width", 1, MAX_SIDE)
    heatmap_height = _whole(file, j, "heatmap_height", 1, MAX_SIDE)
    bodyparts = _names(file, j, "bodyparts", "bodyparts", 1024)
    if not bodyparts:
        _refuse(file, "bodyparts", "must name at least one keypoint")

    if "slots" not in j:
        _refuse(file, "slots", "is missing")
    if not isinstance(j["slots"], list) or len(j["slots"]) != SLOTS:
        _refuse(file, "slots", f"must be a list of {SLOTS}, slot k at index k")
    slots, roles = [], set()
    for k, s in enumerate(j["slots"]):
        where = f"slots[{k}]"
        if not isinstance(s, dict):
            _refuse(file, where, "must be an object with role and keypoints")
        for key in s:
            if key not in ("role", "keypoints"):
                _refuse(file, f"{where}.{key}", "is not a field of a slot")
        role = _text(file, s, "role", f"{where}.role", MAX_NAME_BYTES)
        if role in roles:
            _refuse(file, f"{where}.role", "is another slot's role too")
        roles.add(role)
        names = _names(file, s, "keypoints", f"{where}.keypoints", MAX_KEYPOINTS)
        for n in names:
            if n not in bodyparts:
                _refuse(file, f"{where}.keypoints", f"names '{n}', which is not in bodyparts")
        slots.append(Slot(role, names, tuple(bodyparts.index(n) for n in names)))

    # The names must also make a table the signals message accepts.
    table = message.Table(
        cameras=tuple(message.CameraEntry(k, s.role, f"{name}@{version}", s.names) for k, s in enumerate(slots)),
        pairs=(), signals=(), sound=(),
    )
    try:
        message.table_json(table)
    except message.FormatError:
        _refuse(file, "slots", "make a table the signals message refuses (docs/contracts/signals-message.md)")

    return ModelFacts(
        name, version, animal, starting_model, dlc_version, backbone, onnx_from, input_width, input_height, channels,
        mean, std, stride, locref_scale, apply_sigmoid, clip_scores, heatmap_width, heatmap_height, bodyparts,
        tuple(slots),
    )


@dataclass(frozen=True)
class Resized:
    width: int
    height: int
    scale_x: float  # sensor pixels per model pixel
    scale_y: float


def resized(size: tuple[int, int], facts: ModelFacts) -> Resized | None:
    """The model input size a frame of `size` (width, height) is resized to, keeping its ratio, and the factors back:
    DeepLabCut's KeepAspectRatioResize ("pad"), albumentations' `scale`, and AugmentImage's scales."""
    w, h = size
    if w <= 0 or h <= 0:
        return None
    s = min(facts.input_height / h, facts.input_width / w)
    rw, rh = int(w * s), int(h * s)
    if rw <= 0 or rh <= 0:
        return None
    return Resized(rw, rh, w / rw, h / rh)


def _taps(n_out: int, src: int, dst: int):
    """cv2's INTER_LINEAR geometry along one axis: half-pixel centers, clamped to the edge pixel."""
    at = (np.arange(n_out, dtype=np.float64) + 0.5) * (src / dst) - 0.5
    base = np.floor(at)
    f = at - base
    low = base < 0
    base[low], f[low] = 0, 0
    high = base >= src - 1
    base[high], f[high] = src - 1, 0
    i0 = base.astype(np.int64)
    return i0, np.minimum(i0 + 1, src - 1), f


def preprocess(frame: np.ndarray, facts: ModelFacts) -> np.ndarray:
    """One 8-bit mono frame (height, width) to the network's input (channels, input_height, input_width), float32:
    resize keeping the ratio, pad right and below with 0, Normalize (the contract's "Preprocessing")."""
    frame = np.asarray(frame)
    if frame.dtype != np.uint8 or frame.ndim != 2:
        raise ValueError("a frame is 8-bit mono, (height, width)")
    h, w = frame.shape
    r = resized((w, h), facts)
    if r is None:
        raise ValueError(f"a frame of {w} x {h} cannot be resized to the model's input")
    x0, x1, fx = _taps(r.width, w, r.width)
    y0, y1, fy = _taps(r.height, h, r.height)
    p = frame.astype(np.float64)
    fx_, fy_ = fx[None, :], fy[:, None]
    top = (1 - fx_) * p[y0][:, x0] + fx_ * p[y0][:, x1]
    bottom = (1 - fx_) * p[y1][:, x0] + fx_ * p[y1][:, x1]
    value = np.zeros((facts.input_height, facts.input_width), np.float64)
    value[: r.height, : r.width] = (1 - fy_) * top + fy_ * bottom
    pixel = value.astype(np.float32)
    out = np.empty((facts.channels, facts.input_height, facts.input_width), np.float32)
    for c in range(facts.channels):
        # albumentations' normalize in float32: (pixel - mean * 255) * (1 / (std * 255))
        mean = np.float32(facts.mean[c]) * np.float32(255.0)
        scale = np.reciprocal(np.float32(facts.std[c]) * np.float32(255.0), dtype=np.float32)
        out[c] = (pixel - mean) * scale
    return out


def keypoints(heatmaps: np.ndarray, locrefs: np.ndarray, facts: ModelFacts, slot: int, size: tuple[int, int]):
    """One slot's keypoints, (n, 3) float32 x, y, likelihood in the frame's own pixels, from one frame's heatmaps
    (K, heatmap_height, heatmap_width) and location refinements (2K, ...): DeepLabCut 3's HeatmapPredictor, then its
    rescale to a frame of `size` (width, height). A channel holding NaN gives NaN, NaN, 0."""
    k = len(facts.bodyparts)
    hh, hw = facts.heatmap_height, facts.heatmap_width
    heat = np.asarray(heatmaps, np.float32).reshape(k, hh * hw)
    loc = np.asarray(locrefs, np.float32).reshape(2 * k, hh * hw)
    r = resized(size, facts)
    if r is None:
        raise ValueError(f"a frame of {size} cannot be resized to the model's input")
    s = facts.slots[slot]
    out = np.empty((len(s.names), 3), np.float32)
    for i, j in enumerate(s.channels):
        values = heat[j]
        if np.isnan(values).any():
            out[i] = (np.nan, np.nan, 0.0)
            continue
        if facts.apply_sigmoid:
            values = (np.float32(1) / (np.float32(1) + np.exp(-values))).astype(np.float32)
        best = int(np.argmax(values))  # the first largest, as torch.argmax gives it
        score = np.float32(values[best])
        if facts.clip_scores:
            score = np.float32(min(max(score, np.float32(0)), np.float32(1)))
        cy, cx = divmod(best, hw)
        dx = float(loc[2 * j, best]) * facts.locref_scale
        dy = float(loc[2 * j + 1, best]) * facts.locref_scale
        x_model = cx * facts.stride + 0.5 * facts.stride + dx
        y_model = cy * facts.stride + 0.5 * facts.stride + dy
        x, y = x_model * r.scale_x, y_model * r.scale_y
        if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(score)):
            out[i] = (np.nan, np.nan, 0.0)
            continue
        out[i] = (x, y, score)
    return out
