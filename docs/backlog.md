# Backlog — wl-xspectator

What is open, one line each: `- **XA-NNN** <title> — <date>, <link> — waits on: <what, or nothing>`.
Closing one removes its line in the commit that does the work.

**Next free ID: XA-006.**

## Waiting on another repository
- **XA-001** Ask wl-xtasks for a block of event codes for the named signals; each code is assigned as a signal is added and shown to the PI (the PI, 2026-12-19). — 2026-12-19, [decisions.md](decisions.md) — waits on: wl-xtasks' answer ([asks/wl-xtasks.md](asks/wl-xtasks.md))
- **XA-003** Run `tools/export_onnx.py` on a trained DeepLabCut 3 model and compare with DeepLabCut's keypoints: it has run once, on an untrained ResNet-50 from DeepLabCut's default config, where the two agreed within 0.014 px (the plan's Task 4). — 2026-12-19, [model-folder.md](contracts/model-folder.md) — waits on: wl-xeval's first trained model ([asks/wl-xeval.md](asks/wl-xeval.md))

## Waiting on a machine
- **XA-004** Run the plan's Task 5 on the lab's NVIDIA workstation (RTX 40-series, the PI, 2026-12-19): build with `-DXSPECTATOR_GPU=ON`, run `ctest -L gpu` (the five TensorRT tests, `match_against_deeplabcut` with a model folder of `tools/export_onnx.py`), then `tools/measure_pose.py --machine <label> --camera cameras/example.toml` (the grid) and commit the record under `docs/measurements/<label>/`. Until then the stage 0 lines of TensorRT pose and pose time read "waiting"; then again on rig 1's RTX 5070 Ti before the cameras are ordered (design §9). — 2026-12-19, [CHECKPOINT.md](CHECKPOINT.md) — waits on: the workstation's time
- **XA-005** Find each keypoint's peak on the GPU instead of copying the heatmaps back, if XA-004 shows the copy in the time: an HRNet's heatmaps are at a stride of 2 (DeepLabCut 3.0.3's `hrnet_w32` head), so four frames' maps and refinements at 1920 x 1216 are about 1 GB a set (ARITHMETIC: 4 x 117 channels x 961 x 609 x 4 bytes). — 2026-12-19, [model-folder.md](contracts/model-folder.md) — waits on: XA-004's record
