#!/usr/bin/env python3
"""Writes pose's golden files, `tests/golden/pose-v1/`, from a small fixture network's own PyTorch outputs.

    python3 tools/make_fixture_net.py            # write them (the network part needs PyTorch and onnx)
    python3 tools/make_fixture_net.py --check    # say what differs from what the code makes now; exit 1 if anything

A development machine's tool, never run in CI: CI checks the C++ and the numpy judge against the files it wrote. The
network is untrained and its numbers mean nothing; it holds the operations DeepLabCut 3's heatmap models use (strided
convolutions, group norm, ReLU, max pooling, and the head's transposed convolutions of kernel 3 and stride 2, read
from `models/heads/simple_head.py`), with a batch of 5 (one frame a slot) and an input of 3 x 64 x 96. Seed 0.

Two parts:
- **the network's**: `model.onnx`, `model_fp16.onnx` (the same network in float16, its input and outputs float32:
  what TensorRT builds an FP16 engine from, `docs/contracts/model-folder.md`), `heatmaps.bin`, `locrefs.bin`, PyTorch's
  own outputs for `preprocessed_192x120.bin`. Without PyTorch this part is skipped and says so.
- **the judge's**, made by numpy alone (`wl_xspectator.poseref`, `wl_xspectator.truth`): `model.json`, `inputs.bin`, the
  `preprocessed_*.bin` (192 x 120 halved, 96 x 64 as it is, 48 x 32 doubled, 1920 x 1200 by a formula), `keypoints.json` (from the golden heatmaps), and `truth.bin`. `tests/test_pose.py` checks this
  part is the code's own on every run.

The names below are fixtures, not the lab's keypoints: those are settled with the PI when wl-xgameover's training is
designed (design §4.3).
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wl_xspectator import poseref, truth  # noqa: E402

FOLDER = ROOT / "tests" / "golden" / "pose-v1"
INPUT_W, INPUT_H = 96, 64  # the network's input
FRAME_W, FRAME_H = 192, 120  # the frames of inputs.bin: the small simulated camera's (the plan's Task 3)
BIG_W, BIG_H = 1920, 1200  # the example camera's size (preflight F10: literal here, no camera file read)
BODYPARTS = ("nose", "eye_l", "eye_r", "ear_l", "ear_r", "mouth", "hand_l", "hand_r")
SLOTS = (
    ("face_left", ("nose", "eye_l", "ear_l", "mouth")),
    ("face_right", ("nose", "eye_r", "ear_r", "mouth")),
    ("body_left", ("hand_l", "hand_r", "mouth")),
    ("body_right", ("hand_r", "hand_l")),
    ("face_front", ("nose", "eye_l", "eye_r", "mouth")),
)
STRIDE = 8.0  # the backbone's 16 over the head's 2, as DeepLabCut's PoseModel computes it (models/model.py)
HEATMAP_W, HEATMAP_H = 13, 9  # (6 - 1) * 2 + 3 and (4 - 1) * 2 + 3: a transposed convolution of kernel 3, stride 2

MODEL = {
    "name": "fixture",
    "version": "1",
    "animal": "shared",
    "starting_model": "fixture",  # preflight F11: a fixture's, not a key of the library
    "dlc_version": "fixture",
    "backbone": "fixture",
    "onnx_from": "torch.onnx",
    "input_width": INPUT_W,
    "input_height": INPUT_H,
    "channels": 3,
    "mean": [0.485, 0.456, 0.406],  # DeepLabCut's Normalize (data/transforms.py)
    "std": [0.229, 0.224, 0.225],
    "stride": STRIDE,
    "locref_scale": 7.2801,  # DeepLabCut's locref_std (config/base/head_bodyparts.yaml)
    "apply_sigmoid": True,  # HeatmapPredictor's own defaults; the head config's (false, true) is tested in test_pose
    "clip_scores": False,
    "heatmap_width": HEATMAP_W,
    "heatmap_height": HEATMAP_H,
    "bodyparts": list(BODYPARTS),
    "slots": [{"role": role, "keypoints": list(names)} for role, names in SLOTS],
}


def frames() -> np.ndarray:
    """Five 8-bit frames of 192 x 120, slot k at index k: a gradient, a few bright discs, some noise. Seed 0."""
    rng = np.random.default_rng(0)
    y, x = np.mgrid[0:FRAME_H, 0:FRAME_W]
    out = np.empty((len(SLOTS), FRAME_H, FRAME_W), np.uint8)
    for k in range(len(SLOTS)):
        image = 40 + 60 * (x / FRAME_W) + 30 * np.sin(y / (7 + 3 * k))
        for _ in range(5):
            cx, cy, r = rng.uniform(10, FRAME_W - 10), rng.uniform(10, FRAME_H - 10), rng.uniform(4, 14)
            image[(x - cx) ** 2 + (y - cy) ** 2 < r * r] = rng.uniform(150, 250)
        image += rng.normal(0, 6, image.shape)
        out[k] = np.clip(np.rint(image), 0, 255).astype(np.uint8)
    return out


def big_frame() -> np.ndarray:
    """The 1920 x 1200 frame both languages make from this formula instead of a 2 MB file."""
    y, x = np.mgrid[0:BIG_H, 0:BIG_W].astype(np.int64)
    return ((x * 7 + y * 13 + (x * y) % 61) % 256).astype(np.uint8)


def model_json() -> bytes:
    return (json.dumps(MODEL, indent=2) + "\n").encode()


def facts() -> poseref.ModelFacts:
    with tempfile.TemporaryDirectory() as folder:
        (Path(folder) / "model.json").write_bytes(model_json())
        return poseref.load_model(folder)


def keypoints_json(heatmaps: np.ndarray, locrefs: np.ndarray) -> bytes:
    """poseref's keypoints from the golden outputs: batch entry k is slot k's frame."""
    f = facts()
    slots = []
    for k, (role, names) in enumerate(SLOTS):
        points = poseref.keypoints(heatmaps[k], locrefs[k], f, k, (FRAME_W, FRAME_H))
        slots.append({"role": role, "names": list(names),
                      "keypoints": [[float(v) for v in point] for point in points]})
    lines = [f'{{"frame": [{FRAME_W}, {FRAME_H}], "slots": [']
    for i, slot in enumerate(slots):
        lines.append(f'  {{"role": {json.dumps(slot["role"])}, "names": {json.dumps(slot["names"])}, "keypoints": [')
        rows = [f"    {json.dumps(point)}" for point in slot["keypoints"]]
        lines.append(",\n".join(rows))
        lines.append("  ]}" + ("," if i < len(slots) - 1 else ""))
    lines.append("]}")
    text = "\n".join(lines) + "\n"
    assert json.loads(text) == {"frame": [FRAME_W, FRAME_H], "slots": slots}
    return text.encode()


def small_truth() -> truth.Truth:
    """Three sets of the fixture's keypoints, one hidden, and a head in all but the second: what `pose_test.cpp` reads
    with TruthPose."""
    n = sum(len(names) for _, names in SLOTS)
    x = (np.arange(3 * n, dtype=np.float32).reshape(3, n) * np.float32(1.5)) + np.float32(10.25)
    y = (np.arange(3 * n, dtype=np.float32).reshape(3, n) * np.float32(-0.75)) + np.float32(100.5)
    visible = np.ones((3, n), bool)
    visible[1, 2] = False
    head = np.arange(18, dtype=np.float32).reshape(3, 6) * np.float32(2.5) - np.float32(10)
    head[1] = np.nan
    return truth.Truth(first_trigger=7, slots=SLOTS, x=x, y=y, visible=visible, head=head)


def judged(heatmaps: np.ndarray, locrefs: np.ndarray) -> dict[str, bytes]:
    """The judge's part: everything numpy makes, given the network's outputs."""
    f = facts()
    images = frames()
    batch = np.stack([poseref.preprocess(image, f) for image in images])
    return {
        "model.json": model_json(),
        "inputs.bin": images.tobytes(),
        "preprocessed_192x120.bin": batch.astype("<f4").tobytes(),
        "preprocessed_96x64.bin": poseref.preprocess(images[0][:INPUT_H, :INPUT_W], f).astype("<f4").tobytes(),
        "preprocessed_48x32.bin": poseref.preprocess(images[0][:32, :48], f).astype("<f4").tobytes(),
        "preprocessed_1920x1200.bin": poseref.preprocess(big_frame(), f).astype("<f4").tobytes(),
        "keypoints.json": keypoints_json(heatmaps, locrefs),
        "truth.bin": truth.encode(small_truth()),
    }


def golden_outputs(folder: Path = FOLDER) -> tuple[np.ndarray, np.ndarray]:
    k = len(BODYPARTS)
    heat = np.fromfile(folder / "heatmaps.bin", "<f4").reshape(len(SLOTS), k, HEATMAP_H, HEATMAP_W)
    loc = np.fromfile(folder / "locrefs.bin", "<f4").reshape(len(SLOTS), 2 * k, HEATMAP_H, HEATMAP_W)
    return heat, loc


def network(batch: np.ndarray) -> dict[str, bytes]:
    """The network's part: its ONNX file and PyTorch's own outputs for `batch`. Needs PyTorch and onnx."""
    import onnx
    import torch
    from torch import nn

    torch.manual_seed(0)

    def block(c_in, c_out, groups):
        return [nn.Conv2d(c_in, c_out, 3, stride=2, padding=1), nn.GroupNorm(groups, c_out), nn.ReLU()]

    class Fixture(nn.Module):
        def __init__(self, k: int):
            super().__init__()
            self.backbone = nn.Sequential(
                *block(3, 8, 2), nn.MaxPool2d(3, stride=2, padding=1), *block(8, 16, 4), *block(16, 32, 4),
            )  # stride 16
            self.heatmap_head = nn.ConvTranspose2d(32, k, kernel_size=3, stride=2)
            self.locref_head = nn.ConvTranspose2d(32, 2 * k, kernel_size=3, stride=2)

        def forward(self, x):
            features = self.backbone(x)
            return self.heatmap_head(features), self.locref_head(features)

    Float16 = float16_module()
    model = Fixture(len(BODYPARTS)).eval()
    x = torch.from_numpy(batch)
    with torch.no_grad():
        heat, loc = model(x)
    assert tuple(heat.shape) == (len(SLOTS), len(BODYPARTS), HEATMAP_H, HEATMAP_W), heat.shape
    graph = exported(model, x)
    half = exported(Float16(copy.deepcopy(model)).eval(), x)
    return {
        "model.onnx": graph.SerializeToString(),
        "model_fp16.onnx": half.SerializeToString(),
        "heatmaps.bin": heat.numpy().astype("<f4").tobytes(),
        "locrefs.bin": loc.numpy().astype("<f4").tobytes(),
    }


def exported(model, x, open_batch: bool = False):
    """`model` to ONNX at opset 17, with the contract's tensor names and nothing of the machine that made it: no doc
    strings, no producer version. With `open_batch` the batch is left open (-1), which the contract allows, so a large
    network is traced on a batch of `x`'s size and run at one a slot."""
    import onnx
    import torch

    axes = {name: {0: "batch"} for name in ("image", "heatmap", "locref")} if open_batch else None
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "model.onnx"
        torch.onnx.export(model, (x,), str(path), input_names=["image"], output_names=["heatmap", "locref"],
                          opset_version=17, dynamo=False, dynamic_axes=axes)
        graph = onnx.load(str(path))
    for node in graph.graph.node:
        node.doc_string = ""
    graph.doc_string = ""
    graph.producer_version = ""
    onnx.checker.check_model(graph)
    return graph


def float16_module():
    """The wrapper that makes a network's FP16 file: its weights and arithmetic in float16, its input and outputs
    float32, so the live path feeds and reads it as it does the FP32 one. TensorRT 11 takes the precision from the
    network's own types (NVIDIA's TensorRT 11.0.0 release notes, read 2026-12-19)."""
    import torch

    class Float16(torch.nn.Module):
        def __init__(self, network):
            super().__init__()
            self.network = network.half()

        def forward(self, image):
            heatmap, locref = self.network(image.half())
            return heatmap.float(), locref.float()

    return Float16


def margins(heatmaps: np.ndarray) -> float:
    """The smallest gap between a channel's largest and second largest cell: how far a peak is from a tie."""
    flat = np.sort(heatmaps.reshape(heatmaps.shape[0] * heatmaps.shape[1], -1), axis=1)
    return float((flat[:, -1] - flat[:, -2]).min())


def onnx_weights(data: bytes) -> dict[str, np.ndarray] | None:
    try:
        import onnx
        from onnx import numpy_helper
    except ImportError:
        return None
    graph = onnx.load_from_string(data)
    return {t.name: numpy_helper.to_array(t) for t in graph.graph.initializer} | {
        "ops": np.array([n.op_type for n in graph.graph.node])}


def same_keypoints(a: bytes, b: bytes) -> bool:
    """Whether two keypoints.json are the same but for their numbers' last digits: numpy's `exp` in float32 differs by
    one step between processors (Apple's arm64 and an x86-64 PC, seen 2026-12-23), so each number may differ by 1e-6."""
    a, b = json.loads(a), json.loads(b)
    points = [[slot.pop("keypoints") for slot in side["slots"]] for side in (a, b)]
    if a != b or [len(p) for p in points[0]] != [len(p) for p in points[1]]:
        return False
    return all(len(p) == len(q) and np.allclose(p, q, rtol=0, atol=1e-6)
               for p, q in zip(sum(points[0], []), sum(points[1], [])))


def check(folder: Path = FOLDER, network_part: bool = True) -> list[str]:
    """What differs between `folder` and what the code makes now: an empty list if nothing. The network part is
    compared only when asked and PyTorch is here."""
    problems = []
    heat, loc = golden_outputs(folder)
    made = judged(heat, loc)
    if network_part:
        net = network(np.frombuffer(made["preprocessed_192x120.bin"], "<f4").reshape(-1, 3, INPUT_H, INPUT_W).copy())
        for name in ("heatmaps.bin", "locrefs.bin"):
            if (folder / name).read_bytes() != net[name]:
                problems.append(f"{name} is not PyTorch's output now")
        for name in ("model.onnx", "model_fp16.onnx"):
            ours, theirs = onnx_weights((folder / name).read_bytes()), onnx_weights(net[name])
            if ours is None or ours.keys() != theirs.keys() or any(not np.array_equal(ours[k], theirs[k])
                                                                   for k in ours):
                problems.append(f"{name} does not hold the fixture's operations and weights")
    for name, data in made.items():
        if not (folder / name).exists():
            problems.append(f"{name} is missing")
        elif name == "keypoints.json":
            if not same_keypoints((folder / name).read_bytes(), data):
                problems.append(f"{name} is not the code's")
        elif (folder / name).read_bytes() != data:
            problems.append(f"{name} is not the code's")
    known = set(made) | {"model.onnx", "model_fp16.onnx", "heatmaps.bin", "locrefs.bin"}
    problems += [f"{p.name} is not made by this tool" for p in folder.iterdir() if p.name not in known]
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="compare, write nothing")
    args = parser.parse_args(argv)
    try:
        import onnx  # noqa: F401
        import torch  # noqa: F401
        have_torch = True
    except ImportError:
        have_torch = False
        print("make_fixture_net: PyTorch or onnx is not installed here; the network's part is skipped")
    if args.check:
        problems = check(network_part=have_torch)
        for problem in problems:
            print(problem)
        return 1 if problems else 0
    if not have_torch:
        return 2
    FOLDER.mkdir(parents=True, exist_ok=True)
    f = facts()
    batch = np.stack([poseref.preprocess(image, f) for image in frames()])
    net = network(batch)
    heat = np.frombuffer(net["heatmaps.bin"], "<f4").reshape(-1, len(BODYPARTS), HEATMAP_H, HEATMAP_W)
    loc = np.frombuffer(net["locrefs.bin"], "<f4").reshape(-1, 2 * len(BODYPARTS), HEATMAP_H, HEATMAP_W)
    for name, data in (net | judged(heat, loc)).items():
        (FOLDER / name).write_bytes(data)
    print(f"make_fixture_net: wrote {FOLDER.relative_to(ROOT)}; smallest peak margin {margins(heat):.3g}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
