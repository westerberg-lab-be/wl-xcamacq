# The model folder (contract, version 1)

How a trained pose model reaches the camera PC, and exactly how the live path turns five frames into keypoints with
it. Design §4.3; the plan's Task 4. A model is trained in wl-xgameover, never here (`docs/asks/wl-xgameover.md`).

- **Who writes it:** `tools/export_onnx.py`, from a trained DeepLabCut 3 model, offline (or wl-xgameover, to this
  contract).
- **Who reads it:** `load_model` in C++ (`include/xspectator/pose.hpp`, `src/model_file.cpp`) and in Python
  (`wl_xspectator/poseref.py`), with the same rules; every back end of `Pose`.
- **Nothing in it defaults.** A field that is missing or wrong is refused by its name, and so is a field this contract
  does not have.

## What is in the folder

- `model.onnx`: the network, described under "The network".
- `model_fp16.onnx`: the same network with its weights and arithmetic in float16 and its input and outputs float32,
  for an FP16 TensorRT engine (below, "Engines"). Optional: without it, only FP32 engines are built.
- `model.json`: the facts below.
- `engines/`: TensorRT engines built on the camera PC, each with its record (below, "Engines"). Never built during a
  session.
- `dlc_keypoints.json`: DeepLabCut's own keypoints on held-out frames, written by `tools/export_onnx.py`. The live path
  does not read it; the match test does (the plan's Task 5).

## `model.json`

One JSON object holding exactly these fields:

| Field | Type | What it is |
|---|---|---|
| `name` | string | The model's name. `"<name>@<version>"` is the signals table's `model` (at most 64 bytes in all). |
| `version` | string | Its version, as wl-xgameover numbers it. |
| `animal` | string | The animal ID it was trained for, or `"shared"` for the starting model a new animal uses (design §4.3). |
| `starting_model` | string | The public model it started from: its key in the lab's reference library (wl-xcon's `docs/references/library.bib`, the PI's decision of 2026-12-19). A non-empty string, not checked here (preflight F11); the fixture's is `"fixture"`. |
| `dlc_version` | string | The DeepLabCut version that trained it (`deeplabcut.__version__`). |
| `backbone` | string | The backbone, as DeepLabCut names it (`net_type`). |
| `onnx_from` | string | `"torch.onnx"` when we exported the network ourselves, `"deeplabcut"` if DeepLabCut gave the ONNX file. DeepLabCut 3.0.3 gives none (below), so every folder says `"torch.onnx"` for now (design §4.3). |
| `input_width` | integer | The network's input, in pixels, 1 to 8192. |
| `input_height` | integer | The same, height. |
| `channels` | integer | 1 or 3. DeepLabCut's models take 3 (RGB or BGR); a mono frame is the same gray in each. |
| `mean` | numbers | One per channel, in 0-1 units, as DeepLabCut's Normalize takes them. |
| `std` | numbers | One per channel, above 0. |
| `stride` | number | Input pixels per heatmap cell: the backbone's stride over the head's (DeepLabCut's `get_stride`). |
| `locref_scale` | number | DeepLabCut's `locref_std`: what a location refinement is multiplied by to give pixels. |
| `apply_sigmoid` | boolean | The predictor's `apply_sigmoid`: the heatmaps go through a sigmoid before the peak is found. |
| `clip_scores` | boolean | The predictor's `clip_scores`: the likelihood is clipped to 0-1. At least one of the two must be true, since a likelihood is sent from 0 to 1. |
| `heatmap_width` | integer | The network's heatmap, in cells, as the ONNX file gives it. |
| `heatmap_height` | integer | The same, height. |
| `bodyparts` | names | The network's heatmap channels, in order: DeepLabCut's `bodyparts`. Each 1 to 16 bytes, no two the same. |
| `slots` | list of 5 | Slot k at index k: `{"role": ..., "keypoints": [...]}`, the camera role (as in the rig file) and the keypoints sent for that camera, in the order they are sent, each one of `bodyparts`, at most 36. Roles differ. Together they must make a table the signals message accepts (`docs/contracts/signals-message.md`). |

`apply_sigmoid`, `clip_scores`, `heatmap_width` and `heatmap_height` are not in the plan's list of fields. They are
here because DeepLabCut's predictor takes the first two from each model's own configuration (read below), and the
peak's place cannot be found without the last two.

## The network (`model.onnx`)

- **One input, `image`:** float32, (5, `channels`, `input_height`, `input_width`), the five frames of one set as one
  batch, slot k at index k. The batch may be left open (-1) in the file; it is run at 5.
- **Two outputs, named `heatmap` and `locref`:** float32, (5, K, `heatmap_height`, `heatmap_width`) and (5, 2K, ...),
  K = the number of `bodyparts`. These are the bodypart head's two maps before the predictor: no sigmoid in the graph.
  In `locref`, channel 2j is bodypart j's x offset and 2j+1 its y offset (DeepLabCut reshapes 2K to (K, 2),
  `single_predictor.py` line 80).
- `tools/export_onnx.py` exports with `torch.onnx` at opset 17, through PyTorch's TorchScript-based exporter, which
  PyTorch has marked as deprecated since 2.9 (its warning, read 2026-12-19 with 2.16.0).

## Engines (`engines/`)

The plan's Task 5 (`include/xspectator/engine.hpp`). `xspectator-engine --model DIR --precision fp16|fp32` builds one on the
camera PC's own GPU, beforehand, when the model, TensorRT or the driver changes; **never during a session** (the plan's
Call 11).

- **What it holds for:** its key, `model_version` (`"<name>@<version>"`), `gpu` (the GPU's name and compute capability),
  `tensorrt` (the library loaded, major.minor.patch.build), `driver` (the NVIDIA driver's, by NVML), `cuda` (the CUDA
  runtime's), `precision`, `input_width`, `input_height` (always `model.json`'s: the input comes from there only,
  preflight F14) and `batch` (5).
- **Its file:** `engines/<name>.plan`, where `<name>` is the model, precision, input and batch to read, then the CRC-32
  of the whole key (`file_name`), so an engine made under any other key has another name and is never found. Only
  letters, digits and `@._-`.
- **Its record:** `engines/<name>.json`, one field per member of the key, by that name, and `onnx`, the file it was built
  from. `TensorRtPose` loads only the engine whose name is the key of this machine now, and refuses one whose record
  differs from that key, naming the first field that differs. With none, it refuses: "no engine for this model,
  TensorRT and driver: run xspectator-engine".
- **The precision is the network's.** TensorRT 11 builds every network strongly typed and has no FP16 builder flag
  (NVIDIA's TensorRT 11.0.0 release notes and its "Migrating from TensorRT 10.x to 11.x" guide, read 2026-12-19). So
  FP16 builds from `model_fp16.onnx` and FP32 from `model.onnx`, with TF32 turned off. Both files have one float32 input
  and float32 outputs, so the live path feeds and reads them alike. `tools/export_onnx.py` and
  `tools/make_timing_net.py` write both; PyTorch makes the FP16 file from the same network in half precision, casting
  the input in and the outputs out (`float16_module` in `tools/make_fixture_net.py`).

## Preprocessing (`preprocess`)

DeepLabCut 3's inference transform with its `resize` option, keeping the ratio, to the model's input; then
Normalize. A camera's frames are 8-bit mono, full sensor.

1. **Resize, keeping the ratio.** `s = min(input_height / h, input_width / w)`; the image becomes
   `int(w * s)` x `int(h * s)` (truncated). At `s = 1` nothing changes.
   - DeepLabCut: `build_resize_transforms` puts `KeepAspectRatioResize(mode="pad")` first (`data/transforms.py` lines
     30, 211), whose scale is that minimum (line 382). albumentations 1.4.3's `scale` truncates with `int()` and
     calls `cv2.resize` with `INTER_LINEAR`, and returns the image unchanged at the same size
     (`augmentations/geometric/functional.py` lines 411-423).
   - **Our resampling:** cv2's `INTER_LINEAR` geometry, as OpenCV documents it: destination pixel d samples the
     source at `(d + 0.5) * src / dst - 0.5`, between its two neighbors, clamped at the edge, rows then columns. The
     value is kept in floating point.
   - **Not cv2's to the last bit (UNVERIFIED):** cv2 computes an 8-bit image in fixed point and rounds it, and switches
     to area averaging at an exact halving (equal in exact arithmetic). OpenCV's own source was not read for this.
     The difference is at most about one gray level a pixel. On one untrained ResNet-50 from DeepLabCut's default
     config (2026-12-19, three 192 x 120 frames, `tools/export_onnx.py`), our keypoints came within 0.014 px and
     0.001 in likelihood of DeepLabCut's own. The match against a trained model's (the plan's Task 5) measures what
     it costs where it matters.
2. **Pad right and below with 0** to `input_width` x `input_height`. This is `PadIfNeeded` at `TOP_LEFT`, with a
   constant border (`data/transforms.py` lines 213-218), which puts all the padding right and below (albumentations
   1.4.3, `augmentations/geometric/transforms.py` lines 1265-1269). No value is given, and `cv2.copyMakeBorder` then
   pads with 0 (OpenCV's documented default; its source was not read).
3. **The same gray in every channel.** DeepLabCut reads a frame with `cv2.imread`, which gives a gray image as three
   equal channels, then turns BGR to RGB (`data/image.py` lines 36-38).
4. **Normalize, in float32:** `(pixel - mean * 255) * (1 / (std * 255))`, each product and reciprocal rounded to
   float32.
   - DeepLabCut: `A.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225])` is last
     (`data/transforms.py` line 144). Its inference default is `normalize_images: true` (`config/base/aug_default.yaml`
     line 4).
   - albumentations 1.4.3: `normalize` and `normalize_cv2` (`augmentations/functional.py` lines 83-115).
5. **Channels first:** (channels, height, width) (`data/preprocessor.py` line 336).

## Keypoints (`to_keypoints`)

DeepLabCut 3's `HeatmapPredictor` (`models/predictors/single_predictor.py`), then its `RescaleAndOffset`. For each
keypoint of the slot, on its bodypart's channel j:

1. **The sigmoid**, if `apply_sigmoid` (line 72).
2. **The peak:** the first largest cell in row-major order, `torch.argmax` over `y * heatmap_width + x` (line 108). A
   channel holding a NaN gives NaN, NaN, 0: our rule, since a value that is not known is never sent as known.
3. **The likelihood** is the peak's value, clipped to 0-1 if `clip_scores` (line 86).
4. **In model pixels:** `x = cell_x * stride + 0.5 * stride + locref[2j] * locref_scale`, and the same for y with
   `locref[2j + 1]` (lines 80-81, 158-159).
5. **In the frame's pixels:** `x * (w / int(w * s))`, `y * (h / int(h * s))`, with no offset, since the padding is right
   and below. This is DeepLabCut's `p_original = p_transformed * scale + offset` (`data/preprocessor.py` lines 202,
   218; `data/postprocessor.py` line 380), with the scale taken from the resized image's box.
   - Read as exact: that box's round trip through albumentations' normalized coordinates (UNVERIFIED to the last bit).

DeepLabCut computes steps 4 and 5 in float32; we compute them in double and round the result to float32 once, so the
two can differ by float32's rounding of the result.

**Where a pixel's center falls.** The keypoints come out in DeepLabCut's own coordinates of the full-sensor frame, the
coordinates its labels are in. The network learns its labels, and this path maps back exactly as DeepLabCut does, so a
keypoint here is where DeepLabCut's own analysis of the same frame puts it. Nothing here adds or takes away half a
pixel. Whether those labels put a pixel's center at an integer, as the plan's Global Constraints say pixels do, follows
the labeling tool and is UNVERIFIED.

## What was read, and when

- **DeepLabCut 3.0.3**, the newest on PyPI, read 2026-12-19 from its wheel
  (`deeplabcut-3.0.3-py3-none-any.whl`, SHA-256 `ada90e0cac0a53bbb087a61e3e240dd401baf581db07cb059463fb5c4677d5bd`).
  The files are under `deeplabcut/pose_estimation_pytorch/`:
  - `models/predictors/single_predictor.py`
  - `models/heads/simple_head.py`: the head's transposed convolutions; the trailing ReLU is dropped (line 197).
  - `models/model.py`: stride is the backbone's over the head's, line 265.
  - `config/base/head_bodyparts.yaml`: `apply_sigmoid: false`, `clip_scores: true`, `locref_std: 7.2801`.
  - `data/transforms.py`, `data/preprocessor.py`, `data/postprocessor.py`, `data/image.py`
  - `apis/export.py`: `export_model` writes a `.pt` holding the configuration and weights, no ONNX.
  - `apis/utils.py`: `get_pose_inference_runner`, which `tools/export_onnx.py` uses for DeepLabCut's own keypoints.
- **albumentations 1.4.3**, the newest DeepLabCut 3.0.3 allows (`albumentations<=1.4.3` in its metadata), read the
  same day from its wheel.
- **Its license:** LGPL-3.0-or-later, from the wheel's own `LICENSE` and `METADATA`. Only the offline tool imports it
  (`docs/dependencies.md`).
- **Not read:** OpenCV's `resize` source (step 1 above); top-down, multi-animal and identity models, which the export
  tool refuses.

## The golden files (`tests/golden/pose-v1/`)

Written by `tools/make_fixture_net.py` (PyTorch, seed 0, a development machine's tool). CI checks the C++ and the numpy
judge against them; `tests/test_pose.py` checks every file numpy makes is the code's own.
- `model.json` and `model.onnx`: an untrained fixture network of DeepLabCut's operations, with 8 bodyparts, an input of
  96 x 64, a stride of 8 and 13 x 9 heatmaps. Its names are fixtures, not the lab's keypoints.
- `model_fp16.onnx`: the same network in float16, input and outputs float32, for the FP16 engine's test
  (`tests/cpp/pose_trt_test.cpp`, label `gpu`).
- `inputs.bin`: five 8-bit frames of 192 x 120, slot k at index k, row after row.
- `preprocessed_192x120.bin`: the judge's input for them, float32 (5, 3, 64, 96), little-endian. This is what PyTorch
  ran.
- `preprocessed_96x64.bin`: frame 0's top-left 96 x 64, not resized.
- `preprocessed_48x32.bin`: frame 0's top-left 48 x 32, doubled, where the edges clamp.
- `preprocessed_1920x1200.bin`: the frame of 1920 x 1200 whose pixel (x, y) is `(7x + 13y + (xy mod 61)) mod 256`, which
  both languages make.
- `heatmaps.bin` and `locrefs.bin`: PyTorch's own outputs, float32 (5, 8, 9, 13) and (5, 16, 9, 13).
- `keypoints.json`: the judge's keypoints from those outputs, for frames of 192 x 120.
- `truth.bin`: a truth file of three sets (`docs/contracts/truth.md`).

**Tolerances.**
- The network's outputs, ONNX Runtime against PyTorch: `1e-4 + 1e-3 x |PyTorch's|`. TensorRT's FP32 engine is held to
  the same; its FP16 engine's largest difference is written, not judged, until stage 0 sets its tolerance (design
  §4.3).
- The GPU's preprocessing against the judge's: 1e-6, as the CPU's (`src/preprocess.cu` is `preprocess` line by line, in
  the same precision, with no fused multiply-add).
- Keypoints, C++ against numpy: 1e-4 px and 1e-6 in likelihood.
- Preprocessing: 1e-6.
- A peak placed by hand against the formula above: 1e-3 px.
