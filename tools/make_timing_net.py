#!/usr/bin/env python3
"""An untrained network of a starting model's backbone, as a model folder, to time pose with (design §9 stage 0).

    python3 tools/make_timing_net.py --list
    python3 tools/make_timing_net.py --backbone B --input WxH --to DIR [--bodyparts N]

Timing does not depend on training (design §9), so the stage 0 measurement runs untrained networks of the backbones the
starting model may have, at the input sizes the camera may need (the plan's Call 17: the starting model is chosen
when wl-xgameover's training is designed; the go/no-go reads that model's row). **Never a model to run on an animal:** its
`model.json` says version "untrained" and the folder's `timing_net.json` says how it was made.

- **`--list`** prints each backbone of the starting models the PI named (2026-12-19: "a public pretrained model,
  SuperAnimal family or MacaquePose-trained") with where its model card or files name it. Needs nothing installed.
- **The network** is DeepLabCut 3's own (`PoseModel.build` from the configuration `make_pytorch_pose_config` writes for
  that backbone, a single-animal model with one heatmap head and location refinement, untrained) when DeepLabCut is
  here; else, for a ResNet, torchvision's ResNet at output stride 16 with our heatmap head (one transposed convolution
  of kernel 3 and stride 2, as DeepLabCut's default head for it); an HRNet has no torchvision builder and is refused.
  `timing_net.json` says which.
- **The folder** follows `docs/contracts/model-folder.md`: `model.json`, `model.onnx` and `model_fp16.onnx` (the same
  network in float16, input and outputs float32, for an FP16 TensorRT engine).
- **`--input`** is the network's input. An HRNet's is rounded up to a multiple of 32, as DeepLabCut pads it
  (`auto_padding` in its `config/backbones/hrnet_w32.yaml`), and `timing_net.json` says so.
- **`--bodyparts`** is the number of heatmap channels: 39 by default, SuperAnimal-Quadruped's (DeepLabCut 3.0.3,
  `modelzoo/project_configs/superanimal_quadruped.yaml`, read 2026-12-19). Each camera's slot sends the first 36 of them,
  the most the signals message takes; the network, which is what is timed, keeps them all.

- **Batch normalization is settled first** (`settled`): with its starting averages an untrained HRNet's outputs grow to
  millions, past float16's 65,504, and its FP16 engine gave NaN, whose peaks take no time to find (2026-12-24). One
  pass over noise sets each layer's averages from what reaches it; the operations, and so their time, do not change.

Offline, on a lab machine with PyTorch and onnx; never in CI. Exit 2 when they are missing, 1 when refused.
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

#: Each backbone of the starting models the PI named, with where it is named (read 2026-12-19). RTMPose's (rtmpose_s,
#: _m, _x, also in SuperAnimal-Quadruped's files) are left out: their head is SimCC, not the heatmap head the live
#: path runs (docs/contracts/model-folder.md), so their time would not be the live path's.
SUPERANIMAL = "SuperAnimal-Quadruped, Hugging Face mwmathis/DeepLabCutModelZoo-SuperAnimal-Quadruped"
BACKBONES: dict[str, dict] = {
    "resnet_50": {
        "torchvision": "resnet50",
        "named_by": [
            f"{SUPERANIMAL}: file superanimal_quadruped_resnet_50.pt (repository tree, read 2026-12-19)",
            "MacaquePose-trained DeepLabCut model zoo 'macaque_full', Hugging Face "
            "mwmathis/DeepLabCutModelZoo-macaque_full: file DLC_macaque_full_resnet50.tar.gz (read 2026-12-19); its "
            "card states no backbone, so this is by the file's name only (UNVERIFIED), and it is a DeepLabCut 2 "
            "TensorFlow model",
        ],
    },
    "resnet_101": {
        "torchvision": "resnet101",
        "named_by": [f"{SUPERANIMAL}: file superanimal_quadruped_resnet_101.pt (repository tree, read 2026-12-19)"],
    },
    "hrnet_w32": {
        "torchvision": None,
        "named_by": [
            f"{SUPERANIMAL}: its model card, 'pose_model.pth is an HRNet-w32 compatable for DLC3.0+ Pytorch code', "
            "and file superanimal_quadruped_hrnet_w32.pt (read 2026-12-19)",
        ],
    },
    "hrnet_w48": {
        "torchvision": None,
        "named_by": [f"{SUPERANIMAL}: file superanimal_quadruped_hrnet_w48.pt (repository tree, read 2026-12-19)"],
    },
}
QUADRUPED_BODYPARTS = 39
#: DeepLabCut's Normalize (data/transforms.py) and its head's locref_std (config/base/head_bodyparts.yaml), 3.0.3.
DLC_MEAN = [0.485, 0.456, 0.406]
DLC_STD = [0.229, 0.224, 0.225]
LOCREF_STD = 7.2801


class Refused(Exception):
    pass


def size(text: str) -> tuple[int, int]:
    found = re.fullmatch(r"(\d+)x(\d+)", text)
    if not found or int(found[1]) < 1 or int(found[2]) < 1:
        raise Refused(f"--input must be WxH, not {text!r}")
    return int(found[1]), int(found[2])


def listing() -> str:
    lines = []
    for name, b in BACKBONES.items():
        lines.append(name)
        lines += [f"    named by: {source}" for source in b["named_by"]]
        lines.append(f"    torchvision stand-in: {b['torchvision'] or 'none (needs DeepLabCut)'}")
    return "\n".join(lines)


def network_input(backbone: str, width: int, height: int) -> tuple[int, int]:
    """The input the network is built at: an HRNet's rounded up to a multiple of 32, as DeepLabCut pads it."""
    if backbone.startswith("hrnet"):
        return 32 * math.ceil(width / 32), 32 * math.ceil(height / 32)
    return width, height


def with_deeplabcut(backbone: str, bodyparts: list[str], scratch: Path):
    """DeepLabCut 3's own network for `backbone`, untrained, and what built it."""
    import deeplabcut
    from deeplabcut.pose_estimation_pytorch.config import read_config_as_dict
    from deeplabcut.pose_estimation_pytorch.config.make_pose_config import (
        make_basic_project_config, make_pytorch_pose_config)
    from deeplabcut.pose_estimation_pytorch.models import PoseModel

    project = make_basic_project_config(scratch, bodyparts, 1, multi_animal=False)
    make_pytorch_pose_config(project, scratch / "pytorch_config.yaml", net_type=backbone, save=True)
    cfg = read_config_as_dict(scratch / "pytorch_config.yaml")
    if set(cfg["model"]["heads"]) != {"bodypart"} or cfg["model"]["heads"]["bodypart"].get("type") != "HeatmapHead":
        raise Refused(f"DeepLabCut's {backbone} is not one heatmap head: {sorted(cfg['model']['heads'])}")
    predictor = cfg["model"]["heads"]["bodypart"]["predictor"]
    model = PoseModel.build(cfg["model"])  # pretrained_backbone=False: nothing is downloaded, nothing is trained

    import torch

    class Outputs(torch.nn.Module):
        def __init__(self, pose):
            super().__init__()
            self.pose = pose

        def forward(self, image):
            out = self.pose(image)["bodypart"]
            return out["heatmap"], out["locref"]

    facts = {"stride": float(model.get_stride("bodypart")), "dlc_version": deeplabcut.__version__,
             "apply_sigmoid": bool(predictor.get("apply_sigmoid", True)),
             "clip_scores": bool(predictor.get("clip_scores", False)),
             "locref_scale": float(predictor.get("locref_std", LOCREF_STD))}
    how = f"DeepLabCut {deeplabcut.__version__}: PoseModel.build of make_pytorch_pose_config(net_type={backbone!r})"
    return Outputs(model).eval(), facts, how


def with_torchvision(backbone: str, k: int):
    """torchvision's ResNet at output stride 16 and our heatmap head, untrained, and what built it."""
    import torch
    import torchvision
    from torch import nn

    builder = BACKBONES[backbone]["torchvision"]
    if builder is None:
        raise Refused(f"{backbone} needs DeepLabCut's own builder (torchvision has no {backbone}); install "
                      "DeepLabCut 3 (pyproject's `offline` extra)")
    resnet = getattr(torchvision.models, builder)(weights=None, replace_stride_with_dilation=[False, False, True])

    class Net(nn.Module):
        def __init__(self):
            super().__init__()
            self.backbone = nn.Sequential(*list(resnet.children())[:-2])  # stride 16, 2048 channels
            self.heatmap = nn.ConvTranspose2d(2048, k, kernel_size=3, stride=2)
            self.locref = nn.ConvTranspose2d(2048, 2 * k, kernel_size=3, stride=2)

        def forward(self, image):
            features = self.backbone(image)
            return self.heatmap(features), self.locref(features)

    facts = {"stride": 8.0, "dlc_version": "none", "apply_sigmoid": False, "clip_scores": True,
             "locref_scale": LOCREF_STD}
    how = (f"torchvision {torchvision.__version__}: {builder}(weights=None) at output stride 16, with our heatmap head "
           "(one transposed convolution, kernel 3, stride 2)")
    return Net().eval(), facts, how


def settled(net):
    """`net` with every batch normalization's averages taken from one pass over noise, and back in eval mode."""
    import torch

    norms = [m for m in net.modules() if isinstance(m, torch.nn.modules.batchnorm._BatchNorm)]
    for m in norms:
        m.reset_running_stats()
        m.momentum = None  # the averages of what is seen, not a step towards them
        m.train()
    if norms:
        with torch.no_grad():
            net(torch.randn(4, 3, 256, 256))
    return net.eval()


def build(backbone: str, width: int, height: int, to: Path, bodyparts: int = QUADRUPED_BODYPARTS) -> dict:
    """Writes the folder; returns its `timing_net.json`."""
    import torch

    from make_fixture_net import exported, float16_module
    from wl_xspectator import poseref
    from wl_xspectator.message import MAX_KEYPOINTS
    from wl_xspectator.rig import ROLES

    if backbone not in BACKBONES:
        raise Refused(f"--backbone must be one of {', '.join(BACKBONES)}, not {backbone!r}")
    if to.exists():
        raise Refused(f"{to} exists; nothing is overwritten")
    if not 1 <= bodyparts <= 1024:
        raise Refused("--bodyparts must be 1 to 1024, what a model folder may hold")
    names = [f"k{i:02d}" for i in range(bodyparts)]
    w, h = network_input(backbone, width, height)
    torch.manual_seed(0)
    with tempfile.TemporaryDirectory() as scratch:
        try:
            net, facts, how = with_deeplabcut(backbone, names, Path(scratch))
        except ImportError:
            net, facts, how = with_torchvision(backbone, bodyparts)
    net = settled(net)
    example = torch.zeros(1, 3, h, w)  # traced on one frame, the batch left open: run at one a slot
    with torch.no_grad():
        heat, loc = net(example)
    graph = exported(net, example, open_batch=True)
    half = exported(float16_module()(copy.deepcopy(net)).eval(), example, open_batch=True)
    model = {
        "name": f"timing-{backbone.replace('_', '-')}",
        "version": "untrained",
        "animal": "shared",
        "starting_model": "untrained: for timing only",
        "dlc_version": facts["dlc_version"],
        "backbone": backbone,
        "onnx_from": "torch.onnx",
        "input_width": w,
        "input_height": h,
        "channels": 3,
        "mean": DLC_MEAN,
        "std": DLC_STD,
        "stride": facts["stride"],
        "locref_scale": facts["locref_scale"],
        "apply_sigmoid": facts["apply_sigmoid"],
        "clip_scores": facts["clip_scores"] or not facts["apply_sigmoid"],
        "heatmap_width": int(heat.shape[3]),
        "heatmap_height": int(heat.shape[2]),
        "bodyparts": names,
        # A camera sends at most MAX_KEYPOINTS; the network's size, which is timed, stays as asked.
        "slots": [{"role": role, "keypoints": names[:MAX_KEYPOINTS]} for role in ROLES],
    }
    if tuple(loc.shape[1:]) != (2 * bodyparts, heat.shape[2], heat.shape[3]):
        raise Refused(f"the location refinement is {tuple(loc.shape)}, not twice the heatmaps")
    note = {
        "untrained": True,
        "for": "timing only (design §9: timing does not depend on training); never a model to run on an animal",
        "built_by": how,
        "backbone": backbone,
        "named_by": BACKBONES[backbone]["named_by"],
        "input_asked": [width, height],
        "input": [w, h],
        "input_note": ("rounded up to a multiple of 32, as DeepLabCut pads an HRNet's input"
                       if (w, h) != (width, height) else "as asked"),
        "bodyparts": bodyparts,
    }
    to.mkdir(parents=True)
    (to / "model.json").write_text(json.dumps(model, indent=2) + "\n")
    poseref.load_model(to)  # the contract's own check
    (to / "model.onnx").write_bytes(graph.SerializeToString())
    (to / "model_fp16.onnx").write_bytes(half.SerializeToString())
    (to / "timing_net.json").write_text(json.dumps(note, indent=2) + "\n")
    return note


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--list", action="store_true", help="the backbones, and where each is named")
    p.add_argument("--backbone")
    p.add_argument("--input", help="the network's input, WxH")
    p.add_argument("--to", help="the model folder to write; must not exist")
    p.add_argument("--bodyparts", type=int, default=QUADRUPED_BODYPARTS)
    args = p.parse_args(argv)
    if args.list:
        print(listing())
        return 0
    if not (args.backbone and args.input and args.to):
        p.error("--backbone, --input and --to are required, or --list")
    try:
        import onnx  # noqa: F401
        import torch  # noqa: F401
    except ImportError as e:
        print(f"make_timing_net: needs PyTorch and onnx, offline tools never in CI; missing: {e.name}",
              file=sys.stderr)
        return 2
    try:
        width, height = size(args.input)
        note = build(args.backbone, width, height, Path(args.to), args.bodyparts)
    except Refused as e:
        print(f"make_timing_net: {e}", file=sys.stderr)
        return 1
    print(f"make_timing_net: wrote {args.to}: {note['built_by']}, input {note['input'][0]}x{note['input'][1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
