# Dependencies

One line per dependency: what it is for, its license, and where and when the license was read. A new one needs a
one-line reason where it is declared, a `third_party` entry in `wl.yaml`, and a line here, in the same commit. A
license not read from the project's own files is marked UNVERIFIED. Copyleft or closed licenses also need the PI's
yes.

## In the programs themselves

- **nlohmann/json** (`3.12.0`, pinned by SHA-256) — reads and writes the signals message's table
  (`docs/contracts/signals-message.md`), in its canonical form. Declared under the name and hash wl-xeyes declares it
  with (its `CMakeLists.txt`, read 2026-12-19), so that `xcore`'s declaration, when it comes, is the same one. Headers
  only, used by `src/message.cpp`, and its own build is not run. License: MIT, the text in its `LICENSE.MIT`, read from
  the release archive 2026-12-19. Two of its headers hold others' code under the same license, by their own notices:
  `detail/conversions/to_chars.hpp` and `detail/output/serializer.hpp`. Their notices go with any copy of our programs
  we give away, as its own does.

- **toml++** (`3.5.1`, pinned by SHA-256) — reads the signal file and the acquisition card's file
  (`docs/contracts/signals.md`) in C++. Declared under the name and hash wl-xeyes declares it with (its
  `CMakeLists.txt`, read 2026-12-19; the archive's SHA-256 matched the download that day), so that `xcore`'s
  declaration, when it comes, is the same one. Headers only, used by `src/signals_file.cpp` and `src/daq_file.cpp`;
  its own build is not run. License: MIT, the text in its `LICENSE` ("Copyright (c) Mark Gillard"), read from the
  release archive 2026-12-19.

- **ONNX Runtime** (`1.32.0`, its own C and C++ release, pinned by SHA-256 for Linux x86_64, Linux aarch64 and macOS
  arm64) — runs pose on the CPU (`src/pose_cpu.cpp`), the stand-in for tests, tools and a session without a GPU; never
  the rig's live path. The archives are fetched from its GitHub release, whose stated SHA-256 for each matched the
  downloads on 2026-12-19; the library is linked as it ships, nothing of it is built here. License: MIT, the text in
  the archive's `LICENSE` ("Copyright (c) Microsoft Corporation"), read 2026-12-19. Its `ThirdPartyNotices.txt` lists
  what it bundles, all under permissive licenses except **Eigen, under MPL-2.0** (a file-level copyleft: Eigen's own
  files stay open, nothing else is touched) and Mbed TLS, taken under Apache-2.0 of its two. The notices go with any
  copy of our programs we give away, as its own do. Whether a file-level copyleft inside a dependency needs the PI's
  yes under the policy above has not been put to him yet (2026-12-19).

## Offline tools (a lab machine's; never in CI, never in a session)

- **PyTorch** (`>=2.9`; 2.16.0 here) — runs the fixture network for the golden outputs (`tools/make_fixture_net.py`)
  and exports a trained model's network to ONNX (`tools/export_onnx.py`). License: the wheel's `License-Expression`,
  `Apache-2.0 AND Apache-2.0 WITH LLVM-exception AND BSD-2-Clause AND BSD-3-Clause AND BSL-1.0 AND ISC AND MIT AND
  Zlib`, and its own `LICENSE` (BSD-style, "From PyTorch: ..."), read from the 2.16.0 wheel 2026-12-19.
- **onnx** (`>=1.17`; 1.24.0 here) — checks and writes the ONNX files of both tools. License: Apache-2.0, the
  `License-Expression` of the 1.24.0 wheel, read 2026-12-19.
- **DeepLabCut** (`==3.0.3`) — `tools/export_onnx.py` builds a trained model from its snapshot and runs DeepLabCut's own
  inference for `dlc_keypoints.json`. Pinned to the version whose source `docs/contracts/model-folder.md` was read
  against. License: **LGPL-3.0-or-later**, from the wheel's own `LICENSE` (the GNU LGPL version 3 text), its
  `NOTICE.yml` ("Licensed under GNU Lesser General Public License v3.0") and the `License` field of its `METADATA`,
  read from `deeplabcut-3.0.3-py3-none-any.whl` 2026-12-19. A copyleft license: the PI allowed DeepLabCut in the
  offline export tool on 2026-12-19 ("Allow both", `docs/decisions.md`), once its license was read and recorded, which
  this line does. Only that tool imports it; no program of ours links or ships it.
- **OpenCV** (`opencv-python-headless`, installed with DeepLabCut as its dependency) — `tools/export_onnx.py` reads
  each frame with it to refuse a frame that is not gray. License: Apache 2.0 by the `License` field of the 5.1.0.95
  wheel's `METADATA`, and MIT for the packaging by its `LICENSE.txt`, read 2026-12-19.

## To build and test (nothing here ships)

- **A C++20 compiler** — the language of everything that runs (the design's §11). CI uses Ubuntu 24.04's g++, and
  its clang++ as well in the full check. Built here with Apple clang 21 on a development Mac.
- **CMake** (`>=3.28`) — the C++ build, as in wl-xeyes; 3.28 is Ubuntu 24.04's. License: `Apache-2.0 AND
  BSD-3-Clause`, the `License-Expression` of the cmake 4.5.1 wheel, read 2026-12-19.
- **Ninja** — runs the build; optional, any CMake generator works. License: Apache-2.0, the `License-Expression` of
  the ninja 1.13.2 wheel, read 2026-12-19.
- **GoogleTest** (`1.18.0`, pinned by SHA-256, as in wl-xeyes) — the C++ tests. License: the three-clause BSD text in
  its `LICENSE`, read from the release archive 2026-12-19.
- **Python** (`>=3.11`) — the reference readers, tests and tools; never in a session's live path. The floor wl-xeyes
  has. License: Python Software Foundation License Version 2, as wl-xeyes' record says (UNVERIFIED here).
- **setuptools** (`>=77`) — builds the Python package; 77 for the `license` expression. License: MIT, the
  `License-Expression` of the 84.2.1 wheel, read 2026-12-19.
- **pytest** (`>=8`) — the Python tests. License: MIT, the `License-Expression` of the 9.2.0 wheel, read 2026-12-19.
- **numpy** (`>=2`) — the tests' random buffers now; the simulated rig and the reference judges from the plan's Task 3
  on. License: `BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0`, the `License-Expression` of the 2.5.5 wheel, read
  2026-12-19.
- **coverage** (`>=7.10`) — tells the mutation tool (`tools/mutate.py`, wl-xeyes') which tests reach each function;
  7.10 is the first whose `patch` setting measures the Python programs a test starts. License: Apache-2.0, the
  `License` field of the 7.18.0 wheel, read 2026-12-19.
- **wl-manifest** (a pinned commit) — checks `wl.yaml` in CI. A lab package.

## Expected by the plan, not used yet

Each is added by the task that first needs it (the plan's Tech Stack): libzmq with cppzmq through `xcore`;
CUDA, TensorRT and NVENC's headers (Task 5, the GPU build only; NVIDIA's closed licenses, the PI's yes of 2026-12-19).

## Could not be verified

- That the workflow runs on GitHub: it has not been pushed. The same steps were run by hand on a development Mac, and
  in Ubuntu 24.04 with g++ 13 in a container (the plan's Task 4).
- `tools/export_onnx.py` against a trained DeepLabCut model: none exists yet. It ran once end to end on an untrained
  ResNet-50 that DeepLabCut 3.0.3 built from its own default config (2026-12-19, three 192 x 120 frames): our
  preprocessing and keypoints on the exported file came within 0.014 px and 0.001 in likelihood of DeepLabCut's own.
  An untrained network's heatmaps are nearly flat, so this checks the plumbing, not a trained model's peaks.
- GoogleTest's and CMake's behavior on any Linux but Ubuntu 24.04.
