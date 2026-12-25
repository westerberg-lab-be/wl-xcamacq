#!/usr/bin/env python3
"""A trained DeepLabCut 3 model to a model folder (`docs/contracts/model-folder.md`), with DeepLabCut's own keypoints.

    python3 tools/export_onnx.py --model SNAPSHOT.pt --config pytorch_config.yaml --to DIR --frames DIR \\
        --input WxH --name NAME --version V --animal ID|shared --starting-model KEY --slots SLOTS.json

Offline, on a lab machine with DeepLabCut 3 and PyTorch; never in CI and never in a session (design §4.3). DeepLabCut
is LGPL-3.0-or-later; the PI allowed it here on 2026-12-19 (`docs/decisions.md`, `docs/dependencies.md`).

- `--model` is a training snapshot (`snapshot-*.pt`, its weights under "model") and `--config` the shuffle's
  `pytorch_config.yaml`. Only a bottom-up, single-animal model with one heatmap head and location refinement is taken:
  that is what the live path runs (`include/xspectator/pose.hpp`).
- `--input` is the network's input size. DeepLabCut 3.0.3 gives no ONNX (its `export_model` writes a PyTorch `.pt`,
  `apis/export.py`), so the network is exported here with `torch.onnx`, at a batch of one frame a slot (5), and `model.json` says
  `"onnx_from": "torch.onnx"`. It is written twice: `model.onnx`, and `model_fp16.onnx`, the same network in float16
  with its input and outputs float32, which a TensorRT FP16 engine is built from (TensorRT 11 takes the precision from
  the network's own types; `docs/contracts/model-folder.md`).
- `--slots` is a JSON list of five `{"role": ..., "keypoints": [...]}`, slot k at index k, each keypoint one of the
  model's bodyparts.
- `--frames` is a folder of 8-bit gray images (PNG, PGM or JPEG). DeepLabCut's own inference runs on each, with the
  same `resize` (keeping the ratio) the live path uses, and its keypoints go to `dlc_keypoints.json`, for the match
  test (the plan's Task 5, `match_against_deeplabcut`). wl-xgameover picks the frames (`docs/asks/wl-xgameover.md`).

The folder must not exist yet: nothing is overwritten. Exit 2 when DeepLabCut, PyTorch or onnx is missing.
"""

from __future__ import annotations

import argparse
import copy
import json
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

#: DeepLabCut's Normalize constants (data/transforms.py, `A.Normalize(mean=..., std=...)`), read 2026-12-19, 3.0.3.
DLC_MEAN = [0.485, 0.456, 0.406]
DLC_STD = [0.229, 0.224, 0.225]
#: HeatmapPredictor's own defaults (models/predictors/single_predictor.py), used where a config leaves one out.
PREDICTOR_DEFAULTS = {"apply_sigmoid": True, "clip_scores": False, "location_refinement": True, "locref_std": 7.2801}
IMAGES = (".png", ".pgm", ".jpg", ".jpeg")


class Refused(Exception):
    pass


def parse(argv):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--model", required=True, help="the training snapshot, snapshot-*.pt")
    p.add_argument("--config", required=True, help="the shuffle's pytorch_config.yaml")
    p.add_argument("--to", required=True, help="the model folder to write; must not exist")
    p.add_argument("--frames", required=True, help="a folder of 8-bit gray images for DeepLabCut's own keypoints")
    p.add_argument("--input", required=True, help="the network's input, WxH")
    p.add_argument("--name", required=True)
    p.add_argument("--version", required=True)
    p.add_argument("--animal", required=True, help='an animal ID, or "shared"')
    p.add_argument("--starting-model", required=True, help="its key in the lab's reference library")
    p.add_argument("--slots", required=True, help="JSON: five {role, keypoints}, slot k at index k")
    return p.parse_args(argv)


def offline_tools():
    """DeepLabCut, PyTorch and onnx, or None and what is missing."""
    missing = []
    for name in ("deeplabcut", "torch", "onnx", "cv2"):
        try:
            __import__(name)
        except ImportError:
            missing.append(name)
    return missing


def size(text: str) -> tuple[int, int]:
    found = re.fullmatch(r"(\d+)x(\d+)", text)
    if not found or int(found[1]) < 1 or int(found[2]) < 1:
        raise Refused(f"--input must be WxH, not {text!r}")
    return int(found[1]), int(found[2])


def bodypart_head(cfg: dict) -> dict:
    """The one heatmap head the live path runs, or a refusal naming what is not."""
    if cfg.get("method", "bu") != "bu":
        raise Refused(f"the model is {cfg.get('method')!r}; only a bottom-up model ('bu') is taken")
    meta = cfg.get("metadata", {})
    if meta.get("unique_bodyparts") or len(meta.get("individuals", ["single"])) > 1 or meta.get("with_identity"):
        raise Refused("only a single-animal model without unique bodyparts or identity is taken")
    heads = cfg["model"]["heads"]
    if set(heads) != {"bodypart"}:
        raise Refused(f"the model has heads {sorted(heads)}; only one, 'bodypart', is taken")
    head = heads["bodypart"]
    predictor = {**PREDICTOR_DEFAULTS, **{k: v for k, v in head["predictor"].items() if k != "type"}}
    if head.get("type") != "HeatmapHead" or head["predictor"].get("type") != "HeatmapPredictor":
        raise Refused("only a HeatmapHead with a HeatmapPredictor is taken")
    if not predictor["location_refinement"] or not head.get("locref_config"):
        raise Refused("the model has no location refinement, which the live path needs")
    return predictor


def inference_transform(cfg: dict, width: int, height: int) -> dict:
    """DeepLabCut's inference transform with the live path's resize: Normalize and nothing else of its own. A step set
    to null or false is off, as `build_transforms` reads it; DeepLabCut's own configs write every step so."""
    inference = {k: v for k, v in dict(cfg["data"]["inference"]).items() if v is not None and v is not False}
    resize = inference.pop("resize", None)
    if resize is not None and (resize.get("width"), resize.get("height"), resize.get("keep_ratio", True)) != (
            width, height, True):
        raise Refused(f"the config's inference resize {resize} is not --input {width}x{height}, keeping the ratio")
    if inference != {"normalize_images": True}:
        raise Refused(f"the config's inference transform {inference} holds more than normalize_images, which the "
                      "live path does not do")
    return {"normalize_images": True, "resize": {"width": width, "height": height, "keep_ratio": True}}


def export(args) -> None:
    import cv2
    import deeplabcut
    import numpy as np
    import onnx
    import torch
    from deeplabcut.pose_estimation_pytorch.apis.utils import get_pose_inference_runner
    from deeplabcut.pose_estimation_pytorch.config import read_config_as_dict
    from deeplabcut.pose_estimation_pytorch.data.transforms import build_transforms
    from deeplabcut.pose_estimation_pytorch.models import PoseModel

    from wl_xspectator import poseref

    to = Path(args.to)
    if to.exists():
        raise Refused(f"{to} exists; nothing is overwritten")
    width, height = size(args.input)
    cfg = read_config_as_dict(args.config)
    predictor = bodypart_head(cfg)
    transform = inference_transform(cfg, width, height)
    bodyparts = list(cfg["metadata"]["bodyparts"])
    slots = json.loads(Path(args.slots).read_text())
    frames = sorted(p for p in Path(args.frames).iterdir() if p.suffix.lower() in IMAGES)
    if not frames:
        raise Refused(f"{args.frames} holds no PNG, PGM or JPEG images")

    model = PoseModel.build(cfg["model"])
    model.load_state_dict(torch.load(args.model, map_location="cpu", weights_only=True)["model"])
    model.eval()

    class Outputs(torch.nn.Module):
        """The bodypart head's two maps, as the model folder's ONNX file gives them."""

        def __init__(self, pose):
            super().__init__()
            self.pose = pose

        def forward(self, image):
            out = self.pose(image)["bodypart"]
            return out["heatmap"], out["locref"]

    net = Outputs(model).eval()
    example = torch.zeros(len(slots), 3, height, width)
    with torch.no_grad():
        heat, loc = net(example)
    with tempfile.TemporaryDirectory() as scratch:
        path = Path(scratch) / "model.onnx"
        torch.onnx.export(net, (example,), str(path), input_names=["image"], output_names=["heatmap", "locref"],
                          opset_version=17, dynamo=False)
        graph = onnx.load(str(path))
    for node in graph.graph.node:
        node.doc_string = ""
    graph.doc_string, graph.producer_version = "", ""
    onnx.checker.check_model(graph)
    from make_fixture_net import exported, float16_module  # the FP16 file, made as the fixture's is

    half = exported(float16_module()(copy.deepcopy(net)).eval(), example)

    facts = {
        "name": args.name,
        "version": args.version,
        "animal": args.animal,
        "starting_model": args.starting_model,
        "dlc_version": deeplabcut.__version__,
        "backbone": str(cfg.get("net_type") or cfg["model"]["backbone"].get("model_name")),
        "onnx_from": "torch.onnx",
        "input_width": width,
        "input_height": height,
        "channels": 3,
        "mean": DLC_MEAN,
        "std": DLC_STD,
        "stride": float(model.get_stride("bodypart")),
        "locref_scale": float(predictor["locref_std"]),
        "apply_sigmoid": bool(predictor["apply_sigmoid"]),
        "clip_scores": bool(predictor["clip_scores"]),
        "heatmap_width": int(heat.shape[3]),
        "heatmap_height": int(heat.shape[2]),
        "bodyparts": bodyparts,
        "slots": slots,
    }
    if tuple(loc.shape) != (4, 2 * len(bodyparts), heat.shape[2], heat.shape[3]):
        raise Refused(f"the location refinement is {tuple(loc.shape)}, not twice the heatmaps")

    # DeepLabCut's own keypoints, by its own runner, with the same resize as the live path.
    runner = get_pose_inference_runner(cfg, args.model, batch_size=1, device="cpu", max_individuals=1,
                                       transform=build_transforms(transform))
    found = []
    for frame in frames:
        image = cv2.imread(str(frame))
        if image is None or not (np.array_equal(image[..., 0], image[..., 1])
                                 and np.array_equal(image[..., 1], image[..., 2])):
            raise Refused(f"{frame.name} is not an 8-bit gray image; the cameras are mono")
        prediction = runner.inference([str(frame)])[0]["bodyparts"][0]
        found.append({"file": frame.name, "width": int(image.shape[1]), "height": int(image.shape[0]),
                      "keypoints": [[float(v) for v in row] for row in prediction]})

    to.mkdir(parents=True)
    (to / "model.json").write_text(json.dumps(facts, indent=2) + "\n")
    try:
        poseref.load_model(to)  # the contract's own check, before anything else is written
    except poseref.PoseError:
        (to / "model.json").unlink()
        to.rmdir()
        raise
    (to / "model.onnx").write_bytes(graph.SerializeToString())
    (to / "model_fp16.onnx").write_bytes(half.SerializeToString())
    (to / "dlc_keypoints.json").write_text(json.dumps(
        {"dlc_version": deeplabcut.__version__, "input": [width, height], "bodyparts": bodyparts,
         "frames": found}, indent=1) + "\n")
    print(f"export_onnx: wrote {to} ({len(found)} frames' keypoints by DeepLabCut {deeplabcut.__version__})")


def main(argv=None) -> int:
    args = parse(argv)
    missing = offline_tools()
    if missing:
        print("export_onnx: needs DeepLabCut 3, PyTorch, onnx and OpenCV, offline tools never in CI; missing: "
              + ", ".join(missing), file=sys.stderr)
        return 2
    try:
        export(args)
    except Refused as e:
        print(f"export_onnx: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
