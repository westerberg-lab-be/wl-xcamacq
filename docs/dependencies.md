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

Each is added by the task that first needs it (the plan's Tech Stack): toml++ and libzmq with cppzmq through `xcore`;
ONNX Runtime (Task 4); CUDA, TensorRT and NVENC's headers (Task 5, the GPU build only; NVIDIA's closed licenses, the
PI's yes of 2026-12-19); PyTorch and DeepLabCut (Task 4, offline tools only, DeepLabCut's license read first).

## Could not be verified

- That the workflow runs on GitHub: it has not been pushed. The same steps were run by hand on a development Mac.
- GoogleTest's and CMake's behavior on any Linux but Ubuntu 24.04.
