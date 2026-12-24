# Can one graphics card track four cameras at 100 pictures a second? (XA-004)

**On this card, yes, but only with the pictures shrunk to a third (640 x 400) and a ResNet-50 in FP16.** Four pictures,
one from each camera, then take 8.8 ms (median) and at most 9.6 ms in 10,000 sets, against the 10 ms between sets at
100 a second. That leaves almost nothing over, and video encoding on the same card was not running. No network timed
fits at full size.

**Indicative only.** The card is an RTX 4080 SUPER, not rig 1's RTX 5070 Ti, where this is repeated before the cameras
are ordered (design §9). The networks are untrained: this says how fast they are, not how well they track, least of all
at a third of the size. Whether a third is enough to see the face is not known.

## Four pictures of 1920 x 1200 as one batch, FP16

Frames in memory to keypoints, 39 a camera; 500 sets of warm-up, then 10,000 timed. One network does all four cameras,
face and body.

| Network | Input | Median ms | 99.9% ms | Max ms | Under 10 ms a set (100/s) | TARGET, 12 and 20 ms |
|---|---|---:|---:|---:|---|---|
| ResNet-50, group norm (DeepLabCut's) | 640 x 400 | 8.845 | 9.548 | 9.634 | yes, all | met |
| ResNet-50, batch norm (torchvision's) | 640 x 400 | 5.341 | 5.737 | 5.791 | yes, all | met |
| ResNet-101 | 640 x 400 | 10.631 | 11.075 | 11.238 | no: about 94/s | met |
| HRNet-w32 | 640 x 416 | 29.289 | 29.940 | 29.998 | no | no |
| HRNet-w48 | 640 x 416 | 32.938 | 33.632 | 37.391 | no | no |
| ResNet-50, group norm | 960 x 600 | 21.134 | 22.039 | 22.083 | no | no |
| ResNet-50, batch norm | 960 x 600 | 10.752 | 11.220 | 11.342 | no: about 93/s | met |
| ResNet-101 | 960 x 600 | 17.040 | 17.730 | 17.813 | no | no |
| HRNet-w32 | 960 x 608 | 62.168 | 62.916 | 63.024 | no | no |
| HRNet-w48 | 960 x 608 | 69.757 | 70.526 | 70.622 | no | no |
| ResNet-101, the fastest timed at full size | 1920 x 1200 | 56.077 | 57.170 | 57.345 | no | no |

FP32 is slower in every row; the smallest is 13.3 ms. All rows are in the records below. The rates a second are
ARITHMETIC: 1000 over the median, one set after another, as `TensorRtPose` runs them.

- **DeepLabCut 3.0.3's own `resnet_50` uses group normalization** (`model_name: resnet50_gn` in the configuration it
  writes), and in FP16 is slower than its ResNet-101 at 960 x 600 and above. The batch-norm row is `make_timing_net.py`'s
  torchvision network, built with DeepLabCut hidden from it. Which of the two a public starting model has was not checked.

## Where the time goes

Mean ms of each step at FP16, 2,300 sets each, with a wait after each step (`steps.patch`, a diagnostic, never merged).

| Network, input | Pictures to the card, preprocessing | Network | Heatmaps back | Peaks, on the CPU |
|---|---:|---:|---:|---:|
| ResNet-50 (group norm), 640 x 400 | 1.65 | 5.74 | 1.19 | 0.29 |
| ResNet-101, 640 x 400 | 1.65 | 7.44 | 1.18 | 0.29 |
| HRNet-w32, 640 x 416 | 1.65 | 4.21 | **19.06** | 4.41 |
| HRNet-w48, 640 x 416 | 1.65 | 7.81 | **19.06** | 4.41 |
| HRNet-w32, 960 x 608 | 1.87 | 9.15 | **41.68** | 9.58 |
| HRNet-w48, 960 x 608 | 1.88 | 16.61 | **41.68** | 9.56 |

- **HRNet itself is fast; bringing its heatmaps back is not.** Finding the peaks on the card (XA-005) would leave about
  5.9 ms for HRNet-w32 and 9.5 ms for HRNet-w48 at 640 x 416 (ARITHMETIC: the first two steps, without the peak
  finding's own time).
- **This machine's card runs on 4 PCIe lanes of its 16** (generation 4, by `nvidia-smi`), so its copies are slower than
  the card allows. On 16 lanes they should take about a quarter of the time (ARITHMETIC, not measured).

## The GPU tests

The GPU build's first run on a GPU. All five `ctest -L gpu` tests pass after the changes of `ebb6a36`:
- FP32 matches PyTorch's golden outputs within Task 4's tolerance.
- FP16's largest difference is 0.0040 in a heatmap and 0.00028 in likelihood. One keypoint moved 32.8 px: the fixture
  network is untrained, so its peaks can be near ties. Written down, not judged (`match/trt-fp16-difference.json`).
- `match_against_deeplabcut` ran on an **untrained** ResNet-50 (`make_untrained_snapshot.py`, then
  `tools/export_onnx.py`): within 0.00001 px of DeepLabCut's own on three made-up frames. It checks the path, not a
  trained model's peaks (XA-003).
- Our code asks for no heap memory after start. **TensorRT's own `enqueueV3` does, on every call** (109 requests a set on
  the fixture network), inside NVIDIA's closed library; the hot-path rule cannot hold for it.

## How it was measured

- **Records:** `2026-12-24-pose-<backbone>.md` and `.json` here, one per backbone, by `tools/measure_pose.py --machine
  linux-nvidia --camera cameras/example.toml --backbone <backbone>`. In `2026-12-24-pose/`: the batch-norm rows, the
  steps, the scripts that ran the queue, and what else was on the machine before and after each run (`contexts/`).
- **Commits:** ResNet-50 and -101 at `60c738f`; batch norm, the steps and HRNet at `4c31674`. Between them the timing
  networks' batch normalization is settled first: an untrained HRNet gave NaN in FP16 and was timed about 4 ms too fast
  at 640 x 416. The ResNets' steps, taken with both, did not move by more than 0.15 ms.
- **Machine:** `linux-nvidia` (a label): RTX 4080 SUPER, driver 615.71.09, CUDA 13.5, TensorRT 11.5.0.63, Ryzen 7 9850X3D,
  Fedora 44, g++ 16.2.1, default clocks. A login screen was on the card (about 1 GB of its memory).
- **When:** 24 December 2026, 00:28 to 10:24 CET (UTC+1), one run at a time, none overlapping the machine's backup
  windows. **Load:** the one-minute average was 1.0 to 2.4 around the runs, with nobody else's busy process listed.
