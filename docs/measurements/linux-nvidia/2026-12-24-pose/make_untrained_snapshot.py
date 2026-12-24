"""An untrained DeepLabCut snapshot, its config, three gray frames and the slots file: what tools/export_onnx.py takes.

    python make_untrained_snapshot.py OUT_DIR

No trained model exists yet, so this checks the path from a DeepLabCut snapshot to TensorRT, not a trained model's peaks.
"""
import json, sys
from pathlib import Path
import cv2, numpy as np, torch
from deeplabcut.pose_estimation_pytorch.config import read_config_as_dict
from deeplabcut.pose_estimation_pytorch.config.make_pose_config import make_basic_project_config, make_pytorch_pose_config
from deeplabcut.pose_estimation_pytorch.models import PoseModel
out = Path(sys.argv[1]); (out / "frames").mkdir(parents=True)
names = ["nose", "left_ear", "right_ear", "tail"]
torch.manual_seed(0)
make_pytorch_pose_config(make_basic_project_config(out, names, 1, multi_animal=False), out / "pytorch_config.yaml", net_type="resnet_50", save=True)
cfg = read_config_as_dict(out / "pytorch_config.yaml")
torch.save({"model": PoseModel.build(cfg["model"]).state_dict()}, out / "snapshot-000.pt")
rng = np.random.default_rng(0)
for i in range(3):
    small = rng.integers(0, 256, (8, 12), np.uint8)
    cv2.imwrite(str(out / "frames" / f"{i}.pgm"), cv2.resize(small, (192, 120), interpolation=cv2.INTER_CUBIC))
(out / "slots.json").write_text(json.dumps([{"role": r, "keypoints": names} for r in ("face_left", "face_right", "body_left", "body_right")]))
