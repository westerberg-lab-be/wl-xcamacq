# CHECKPOINT — wl-xcamacq

Rewritten in place at the end of every session; what moved is in `git log`.

## Where the build is (2026-12-19)
**The build plan is approved and building on branch `build-1`** (the plan:
`docs/superpowers/plans/2026-12-19-wl-xcamacq-no-hardware.md`). Nothing is ordered; no camera is chosen. The eye
cameras are a Blackfly S pair at 500/s (the PI, 2026-12-19), so the behavior cameras follow Teledyne FLIR (design
§3.1), model still open; a fiber link for USB cameras is being looked into.

- **Done on `build-1`: Task 2**, the skeleton (CMake, the Python package, CI, the skeleton test, the mutation tools
  copied from wl-xeyes) and **the signals message, byte by byte**: `docs/contracts/signals-message.md`, its Python
  reference with `Reader` (`wl_xcamacq/message.py`), its C++ (`include/xcamacq/message.hpp`), the golden files
  (`tests/golden/message-v1/`, `tools/make_golden.py`), the CRC-32 (`include/xcamacq/crc32.hpp`) and the counting
  `operator new` every test program links (`tests/cpp/allocations.*`). The asks to wl-xcon, wl-xpreproc and wl-xeyes
  are in `docs/asks/`; XA-002 is closed by them.
- **Done on `build-1`: Task 4, pose.** One interface, `Pose` (`include/xcamacq/pose.hpp`), turns four frames into
  keypoints in full-sensor pixels. `CpuPose` runs the model on ONNX Runtime 1.32.0 (the stand-in; the GPU's is Task
  5); `TruthPose` reads a simulation's truth file (`docs/contracts/truth.md`) and adds the asked noise. A model is a
  folder, `model.json` and `model.onnx` (`docs/contracts/model-folder.md`, read against DeepLabCut 3.0.3's source);
  `tools/export_onnx.py` makes one from a DeepLabCut 3 snapshot (offline; DeepLabCut is LGPL, the PI's yes). The
  judge is numpy (`wl_xcamacq/poseref.py`); the golden network is PyTorch's (`tools/make_fixture_net.py`,
  `tests/golden/pose-v1/`). wl-xeval's ask for model folders: `docs/asks/wl-xeval.md`.
- The design: `docs/superpowers/specs/2026-12-16-wl-xcamacq-design.md`. The PI's decisions: `docs/decisions.md`.

**To build and test** (a development Mac has no NVIDIA GPU; the GPU option stays OFF):

    python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
    PATH="$PWD/.venv/bin:$PATH" cmake -S . -B build -G Ninja && cmake --build build
    ctest --test-dir build -LE gpu --output-on-failure --no-tests=error && .venv/bin/pytest -q

## What is next
1. The plan's order from here: Tasks 3a, 7 and 5 (they need nothing from wl-xeyes). Task 1 (`xcore`) waits for
   wl-xeyes' XY-076 and its `build-1-linux` branch to merge.
2. The full check (`ci.yml`, started by hand) has not run: nothing is pushed. It runs once, before the merge ask.

## Open with the PI
- ONNX Runtime bundles Eigen under MPL-2.0, a file-level copyleft (`docs/dependencies.md`): whether the dependency
  policy needs his yes for that has not been put to him.
- The asks in `docs/asks/` wait on their repositories' owners.
