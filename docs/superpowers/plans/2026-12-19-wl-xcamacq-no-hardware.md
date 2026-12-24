# wl-xcamacq without hardware: implementation plan

> **The repository was named wl-xcamacq until 2026-12-23.** This dated document is left as written: read `xcamacq` in it
> as `xspectator`, in every name, and the magics `XCSG` and `XCFR` as `XSSG` and `XSFR`.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task by task. Steps use checkbox (`- [ ]`) syntax for tracking.
> The PI's process rule governs (2026-11-07): "a plan is a design and a list of tests, built once"; **a fresh builder per
> task**, no per-task review, **one whole-build review at the end**. A builder sees its own task, this header, Global
> Constraints, Review Focus, Calls, the design, and the Interfaces blocks of earlier tasks. No complete code is given
> here; the tests are the specification.

**Status: written 2026-12-19 for the PI's review; not started.**

> **Two tasks change wl-xeyes, and need its owner's (the PI's) yes before they start: Task 1 and Task 10.** They cut
> the shared layer, `xcore`, out of wl-xeyes on wl-xeyes branches, under wl-xeyes' own review, welfare items and clean
> room. Nothing in wl-xeyes moves on this plan's approval alone.

**Goal:** everything in the design's §10 that needs no hardware (steps 1 to 9, steps 1 to 4 first), ending at its stage
0 gate: simulated and played video in, named signals out to a reference reader, files and copies checked, every fault
handled, and every GPU number marked as waiting for a named NVIDIA machine.

**Architecture:** one C++ program, `xcamacq-track`, on wl-xeyes' `xcore` library. Four cameras (simulated, or footage
played from files) feed per-camera rings; `gather` groups each trigger's four frames into a set; `pose` turns the newest
set into keypoints (TensorRT on the GPU, ONNX Runtime on the CPU as the stand-in, or the simulation's truth); `signals`
and `sound` turn keypoints and the acquisition card's channels into named signals; `send` puts them on the cable;
`encode` and `record` write the video and the rows. Python draws the simulated rig, holds the reference readers and
judges, and drives whole sessions. `xcamacq-run` restarts the program; `xcamacq-copy` copies and checks.

**Tech Stack:** C++20, CMake ≥3.28, GoogleTest; Python ≥3.11, numpy, pytest. From `xcore`: toml++, nlohmann/json,
libzmq and cppzmq. Added by the task that first needs each: ONNX Runtime (Task 4), CUDA and TensorRT (Task 5, GPU build
only), FFmpeg's `nv-codec-headers` (Task 6, GPU build only). Offline tools only, never in CI: PyTorch (Task 4), DeepLabCut
(Task 4, its license read first).

**Spec:** `docs/superpowers/specs/2026-12-16-wl-xcamacq-design.md`, approved 2026-12-19 (§N below are its sections).
**Superseded on one point, by the PI's choice of 2026-12-19:** the eye cameras are a Teledyne FLIR Blackfly S pair at
500/s (BFS-U3-04S2M, USB3), so §3.1's "open", its table of routes, and the date of 29 January 2027 no longer hold. The
behavior cameras follow that maker; **their model is still open**, so every camera number comes from a camera file. The
design is not rewritten here.

**Where:** wl-xcamacq branch `build-1` off `main`; side-by-side tasks each get a worktree and merge into `build-1` in task
order. wl-xeyes branches `xcore-1` (Task 1) and `xcore-2` (Task 10) off wl-xeyes `main`. Ledger, git-ignored:
`.superpowers/sdd/2026-12-19-wl-xcamacq-no-hardware/`; **each builder's scratch folder is `task-<N>/` inside it**, never
a shared one.

## Order, and what waits on what

| Task | Repo | Needs | May run beside | Waits on something outside |
|---|---|---|---|---|
| **1 `xcore`, wave 1** | wl-xeyes | **the PI's yes**; no open wl-xeyes branch changing a file that moves | 2, 4, 5, 7 | The supervisor fix XY-076, unless the PI says go first |
| 2 Skeleton, the signals message, golden files, asks | xcamacq | nothing | 1, 4 | Adoption by wl-xcon; nothing here waits for it |
| 3 Four cameras: simulated, played, gathered | xcamacq | 1 merged on wl-xeyes `main`, 2 | 4, 5, 7 | |
| 4 Pose: the interface, the CPU stand-in, the golden outputs | xcamacq | 2 | 1, 3, 7 | |
| 5 Pose on the GPU, and the tool that times it | xcamacq | 4 | 3, 6, 7 | **The measurement: a named NVIDIA machine** |
| 6 Encoding and one-minute files | xcamacq | 3, 4 (`FrameRef`) | 5, 7 | NVENC's capacity: the same machine |
| 7 Signals and sound features | xcamacq | 2, 4 | 3, 5, 6 | The real list of signals: the PI, with the first task |
| **8 The program, a whole simulated session** | xcamacq | 1-7 | 10 | wl-xcon's reader, for the session through wl-xcon |
| 9 The files under `xcamacq/` | xcamacq | 8 | 10, 13 | Version 1 waits on wl-xpreproc's agreement |
| **10 `xcore`, wave 2: the copy** | wl-xeyes | **the PI's yes**; 1 merged; no open branch changing `copy.*` | 2-9 | |
| 11 After the session: copy, read back, remove | xcamacq | 9, 10 | 12, 13 | The real NAS: later |
| 12 Control, pictures, models, mounts, mock-ups | xcamacq | 8, 9 | 11, 13 | The console pages: the PI's yes to the mock-ups, then wl-xcon |
| 13 The state warnings | xcamacq | 8 | 11, 12 | |
| 14 Faults and restart | xcamacq | 9, 11, 12 | | |
| 15 The stage 0 gate | xcamacq | all | | The waits of Tasks 5, 6 and 8 |

Tasks 1 to 5 are §10's steps 1 to 4 and come first; 2, 4 and 5 need nothing from wl-xeyes and may start at once.

## Global Constraints

- **Clean room, for everyone who touches `xcore`** (wl-xeyes' `CLEANROOM.md`, read first). No one opens, fetches,
  searches or quotes OpenIris or OpenIrisDPI material, nor the three neighboring files `CLEANROOM.md` names, nor
  wl-xeyes' `wl_xeyes/bridge.py`. The builders of Tasks 1 and 10 add their row to its "Who has read what".
- **wl-xcon and wl-xpreproc are not opened** by any builder of this plan. What we need from them is written in
  `docs/asks/<repo>.md`; what they answer comes back there. Their work is their owners'.
- **No camera is chosen, nothing is ordered.** No number belonging to a camera, lens or acquisition card appears in code
  or defaults: it comes from `cameras/<model>.toml`, `rig/<rig>.toml` or `daq/<model>.toml`. The example files say
  they are examples.
- **The GPU is optional to build and never assumed.** `option(XCAMACQ_GPU "CUDA, TensorRT and NVENC" OFF)`. CI's push
  job and every CPU test build with it OFF. GPU tests carry the ctest label `gpu` and run only on a machine that has
  one. A GPU back end asked for in a CPU build refuses by name; a GPU line of any record is "waiting", never passed.
- **Every speed is a TARGET** until its script has a record (the table below). Tests assert no time, except a
  configured wait on a simulated clock.
- **Hot path**, frame to sent signal: no allocation after `arm`, no file or log writing, no lock another thread can
  hold, no unbounded loop. Task 8's allocation test covers it; each later task keeps it passing.
- **A signal that is not known is never sent as known.** "Not measured" always carries its reason.
- **Units and axes.** Pixels are full-sensor pixels of the camera that took them, x right, y **down**, a pixel's center
  at an integer. Times are integer ns. Lab time is ns since 1970 UTC; "the rig's clock" is wl-xcon's, by xcore's time
  messages.
- **Welfare.** Nothing here switches, raises or dims a lamp: the behavior lamps are wl-xeyes' welfare item 2 (the PI,
  2026-12-19). "Not drinking" is judged in wl-xcon and is ordinary code. A task that touches anything welfare-shaped
  says so.
- **Nothing is pushed or created on GitHub by a builder. Never `git stash`.** Nothing changes in a neighbor's
  repository except wl-xeyes, in Tasks 1 and 10, once approved.
- **The repository is public.** `tests/test_skeleton.py` catches home paths, addresses and retired navies; names and
  machine names are the builder's to catch. A measurement names its machine by a label and its GPU by model.
- **Dependencies:** one-line reason where declared, a `third_party` entry in `wl.yaml`, a line in
  `docs/dependencies.md` with the license read from the project's own files and the date, else UNVERIFIED. Copyleft or
  closed licenses need the PI's yes (see the questions at the end).
- **Commit only behind both suites, in one chain**, from the task's worktree:
  ```bash
  set -o pipefail; cmake --build build && ctest --test-dir build -LE gpu --output-on-failure --no-tests=error | tail -3 \
    && pytest -q 2>&1 | tail -5 && wl-check . && git add <files> && git commit -F <message file>
  ```
  Read the last lines, not the exit code. Messages end with the session's attribution lines.
- **Docs in the same commit** where a task changes what one says; `docs/CHECKPOINT.md` rewritten at each task's end; a
  backlog line (`XA-NNN`) for anything deferred.
- **The full check** (`ci.yml`, started by hand) runs once, before the merge ask.

## Review Focus

1. **A frame put in another trigger's set.** Cameras opened at different times count triggers from different origins.
   Task 3's `test_a_camera_opened_late_joins_the_right_sets` and `test_a_camera_one_trigger_behind_is_caught_by_the_barcode`.
2. **A gap read as on or off.** A stretch of low likelihood inside an "on" must be "not measured", and the hold must
   start again after it. Task 7's `test_a_gap_is_never_on_or_off`.
3. **A loud sound read as a dead mic.** A burst clipped at −5 V for a few ms is sound, not the sentinel. Task 7's
   `test_a_clipped_sound_is_not_the_sentinel`.
4. **A new model read with the old table.** After a model change mid-session, a reader must not lay the new rows over
   the old keypoint names. Task 2's `test_a_new_table_is_never_read_with_the_old`; Task 12's
   `test_a_model_change_sends_a_new_table_first`.
5. **A CPU build that reports a GPU line passed.** Task 5's `test_a_gpu_back_end_in_a_cpu_build_refuses_by_name`;
   Task 15's `test_a_cpu_build_never_reports_a_gpu_line_passed`.

## Calls taken in this plan

1. **`xcore` is consumed by CMake `FetchContent` at a full commit SHA**, `SOURCE_SUBDIR xcore`, from wl-xeyes' public
   remote, and only a commit on wl-xeyes `main`. Why: the design chose it (§4.1); the pin is one reviewed line in one
   file; only `xcore` is built, not the tracker; there is no submodule state to forget and CI clones nothing
   recursively; and `FETCHCONTENT_SOURCE_DIR_WL_XEYES` points a builder at a local wl-xeyes branch without changing the
   pin. Python tests that need wl-xeyes' time peer install `wl_xeyes` at the same SHA; a test holds the two pins equal.
2. **`xcore` comes out in two waves.** Wave 1 (Task 1) moves code that needs no behavior change. Wave 2 (Task 10)
   generalizes the copy, which is woven through wl-xeyes' recording; it is later and its own branch.
3. **Moved code lives in namespace `xcore`, under `xcore/include/xcore/`.** wl-xeyes keeps a forwarding header at every
   old path (`#include "xcore/<name>.hpp"` and `namespace xeyes { using namespace xcore; }`), so no wl-xeyes test file
   changes. A name clash is fixed by using-declarations instead, and said in the commit.
4. **Not shared in wave 1:** `Kept` (its names and memory are xeyes-run's), `Preview` and `Control` (built around eyes),
   `Sender` (bound to the live sample), the recorder, `version.cpp`'s `program()`. wl-xcamacq writes its own sender,
   preview publisher and signs memory on xcore's `connected_udp`, `Descriptor`, `Wake`, `Queue` and `Newest`. This
   narrows §4.1's "send framing" and "preview transport" to those pieces.
5. **wl-xcamacq keeps its own frame record, `XCFR`** (the design's second option in §4.1). wl-xeyes' tests require `pack`
   to refuse a non-eye (`tests/cpp/camera_test.cpp`, `tests/test_rawvideo.py`), so accepting one would not keep its
   suite green.
6. **wl-xcamacq reads its own camera file** with xcore's TOML reader and fills `xcore::CameraFacts`; the eye-only fields
   (`um_per_px`, `qe_850`, `camera_below_deg`, `lamp_below_deg`) are NaN. `xcore::load_camera` is not used.
7. **The message has two kinds**, a table (keypoint, signal and feature names, sent at open, at each change and every
   second) and pulses (fixed layout given the table). Each pulse message carries the newest record and the one before.
   It carries the rig's clock, as wl-xeyes' samples do, **and** lab time, which §5 names.
8. **"Pulse" here is the behavior cameras' set number**, counted from the program's first aligned trigger, not the eye
   box's pulse (there is no link to the eye box, §3.3).
9. **Sets are aligned by arrival and checked by the barcode line**, which is recorded and never decoded here.
10. **The CPU stand-in is ONNX Runtime running the same ONNX file** as TensorRT. Both are judged against one set of golden
    network outputs, made by PyTorch from a small fixture network. Whole sessions use `TruthPose`, the simulation's
    keypoints with noise.
11. **The TensorRT engine is never built during a session.** `xcamacq-engine` builds it beforehand; a missing or stale
    engine makes pose "not measured: model" and warns. FP16 is the default precision, FP32 the fallback; the match test
    and stage 0 decide.
12. **Video is an elementary stream plus our index**, one file per minute of sets, all four cameras cut at the same set.
    Codec is a setting, default HEVC; the bitrate default is §3.5's ASSUMED 50 Mb/s; stage 1 fixes both. The CPU
    stand-in writes the frames unencoded in the same layout.
13. **No raw sound is recorded here**: the sync box records MIC, MIC2 and ACC on the lab clock (§3.4). Live features are
    placed by arrival, with the card's delay from its file, and say so. A band with no edges set is "not measured: not
    set": the plan picks no science-facing number.
14. **No list of named signals ships.** The rule kinds are built; §4.4's examples are test fixtures (the PI: the list is
    settled with the first task).
15. **No stereo in this plan.** 3D points and "looking away" are "not measured: not calibrated" until the bench plan.
16. **A lost camera is reopened on `reopen`**, which wl-xcon sends between trials (§7) or a person presses. Until then it
    stays "not measured", and the state says why.
17. **Timing runs over a grid** of backbones and input sizes, since the starting model is chosen when wl-xeval's training
    is designed (the PI, 2026-12-19). The go/no-go reads the row of that model.
18. **The DeepLabCut-to-ONNX export tool lives here**, where its match test is (§4.3); wl-xeval may adopt it.

## Speeds: every one a TARGET, its script, its record

Records go to `docs/measurements/<label>/<date>-<name>.md` with the raw `.json` beside. A record names the machine by a
label, its GPU by model, and the driver, CUDA and TensorRT versions; a CPU stand-in's record says it is not a GPU number.

| TARGET (§4.2, §3.5) | Script | Task | Record | Machine it needs |
|---|---|---|---|---|
| Pose, four frames as one batch: 12 ms median, 20 ms for 99.9% | `tools/measure_pose.py` | 5 | `pose` | **a named lab NVIDIA GPU**; then rig 1's 5070 Ti, before cameras are ordered (§9, Q5) |
| Four streams encoded at the camera file's size and 100/s, none dropped (UNVERIFIED) | `tools/measure_encode.py` | 6 | `encode` | the same |
| Signals, pack, send, arrive: 1 / 3 ms | `tools/measure_path.py` | 8 | `path` | any Linux PC on loopback; then two |
| Four streams' files written, 25 MB/s (ARITHMETIC) | `tools/measure_write.py` | 9 | `write` | any Linux PC; then the camera PC |
| Copy, read back, check | `tools/measure_copy.py` | 11 | `copy` | any Linux PC; then the NAS |
| End of exposure to memory: 3 / 6 ms | not in this plan: a camera | stage 1 | | the bench |
| Middle of exposure to wl-xcon: 17 / 30 ms | not in this plan: the rig | stage 2 | | rig 1 |

## File structure

| File | Task | Responsibility |
|---|---|---|
| wl-xeyes `xcore/`, `tools/xcore_moved.py`, `docs/xcore.md` | 1, 10 | the shared layer, and the proof it only moved |
| `CMakeLists.txt`, `pyproject.toml`, `.github/workflows/ci.yml`, `tests/test_skeleton.py`, `docs/dependencies.md` | 2 | the skeleton |
| `docs/contracts/signals-message.md`, `include/xcamacq/message.hpp`, `src/message.cpp`, `wl_xcamacq/message.py`, `tests/golden/message-v1/` | 2 | the message, byte by byte |
| `docs/asks/wl-xcon.md`, `wl-xpreproc.md`, `wl-xeyes.md`, `wl-xtasks.md`, `wl-xeval.md` | 2, then later | what we need of each |
| `cameras/example.toml`, `rig/example.toml`, `include/xcamacq/rig.hpp`, `frame.hpp`, `footage.hpp`, `gather.hpp` | 3 | four cameras and their sets |
| `wl_xcamacq/simrig.py`, `frames.py`, `tools/make_footage.py` | 3 | the simulated rig, with truth; footage to records |
| `include/xcamacq/pose.hpp`, `src/pose_cpu.cpp`, `pose_truth.cpp`, `wl_xcamacq/poseref.py`, `tests/golden/pose-v1/`, `docs/contracts/model-folder.md` | 4 | pose, and its judge |
| `include/xcamacq/pose_trt.hpp`, `engine.hpp`, `src/pose_trt.cpp`, `preprocess.cu`, `xcamacq_engine.cpp`, `xcamacq_measure.cpp` | 5 | pose on the GPU; its timing |
| `include/xcamacq/encode.hpp`, `minutes.hpp`, `src/encode_raw.cpp`, `encode_nvenc.cpp`, `docs/contracts/video-index.md` | 6 | the video |
| `include/xcamacq/signals.hpp`, `sound.hpp`, `daq.hpp`, `wl_xcamacq/signalsref.py`, `simsound.py`, `docs/contracts/signals.md` | 7 | signals and sound |
| `include/xcamacq/track.hpp`, `sender.hpp`, `src/xcamacq_track.cpp`, `wl_xcamacq/session.py` | 8 | the program |
| `include/xcamacq/record.hpp`, `wl_xcamacq/files.py`, `docs/contracts/xcamacq-files.md`, `tests/golden/files-v1/` | 9 | `xcamacq/` |
| `src/xcamacq_copy.cpp` | 11 | the copy |
| `include/xcamacq/control.hpp`, `preview.hpp`, `mounts.hpp`, `docs/contracts/control.md`, `docs/mockups/` | 12 | the console's side |
| `include/xcamacq/warnings.hpp`, `docs/contracts/warnings.md` | 13 | drowsy, agitated, looking away |
| `src/xcamacq_run.cpp`, `include/xcamacq/signs.hpp`, `docs/contracts/faults.md` | 14 | start, watch, restart |
| `tools/stage0.py` | 15 | the gate |

## Steps, the same in every task

- [ ] **Step 1:** write the task's tests; run them; see them fail for the right reason (a missing symbol proves nothing).
- [ ] **Step 2:** implement to the Interfaces block.
- [ ] **Step 3:** run the task's tests. Break each new check by hand once, see the test name it, put it back; for Python,
  `tools/mutate.py` on the new module.
- [ ] **Step 4:** the docs the task names, `docs/CHECKPOINT.md`, then the Global Constraints chain.

---

# Phase A: §10 steps 1 to 4

### Task 1: `xcore` out of wl-xeyes, wave 1 (§4.1, §10 step 1) — **wl-xeyes; needs the PI's yes before it starts**

**Before starting:** the PI's yes is recorded in wl-xeyes' `docs/decisions.md`. For every open wl-xeyes branch,
`git diff --stat main...<branch>` names no file in the table below; today `xy070-disk-filling` and `xy072-lamp-band` do
not, and **XY-076** (the split wait, welfare item 1) waits on the PI (the question at the end). Branch `xcore-1` off
wl-xeyes `main`; the work follows wl-xeyes' `CLAUDE.md`, `CLEANROOM.md` and its commit chain, not this repository's.

**Files that move** (old → new; each old path keeps a forwarding header, Call 3):

| Old | New |
|---|---|
| `include/xeyes/camera.hpp`; `src/camera.cpp`, `camera_sim.cpp`, `camera_file.cpp`, `camera_push.cpp`, `toml_camera.cpp` | `xcore/include/xcore/camera.hpp`; `xcore/src/` |
| `include/xeyes/clock.hpp`, `src/clock.cpp` | `xcore/include/xcore/clock.hpp`, `xcore/src/clock.cpp` |
| `include/xeyes/lab_clock.hpp`, `src/lab_clock.cpp` | `xcore/include/xcore/lab_clock.hpp`, `xcore/src/lab_clock.cpp` |
| `include/xeyes/space.hpp`, `src/space.cpp` | `xcore/include/xcore/space.hpp`, `xcore/src/space.cpp` |
| `src/restarter.hpp`, `src/restarter.cpp` (**welfare item 1**, moved unchanged) | `xcore/include/xcore/restarter.hpp`, `xcore/src/restarter.cpp` |
| `src/control_socket.hpp`, `src/control_asked.hpp`, `src/control_shape.hpp` **without `kAnswerWithinS`**, which stays in wl-xeyes' forwarding header | `xcore/include/xcore/` |
| `src/path.hpp`, `src/bytes.hpp`, `src/udp.hpp`, `src/toml_file.hpp` | `xcore/include/xcore/` |

**New:** `xcore/include/xcore/barcode.hpp` (`enum class Barcode` and `kErrorUnknown`, from `live.hpp`, which now aliases
them: `using Barcode = xcore::Barcode;`); `xcore/include/xcore/version.hpp`, `xcore/src/version.cpp`
(`std::string_view xcore::version() noexcept`, the same string as wl-xeyes' `version()`; `simulated_report` uses it);
`xcore/CMakeLists.txt`; `tools/xcore_moved.py`; `docs/xcore.md`; `tests/test_xcore.py`.

**`xcore/CMakeLists.txt`:** a project of its own (`wl_xcore`, CMake 3.28, C++20) that builds standalone and under
wl-xeyes' `add_subdirectory(xcore)`. It takes over the `FetchContent` declarations of toml++, nlohmann/json, libzmq and
cppzmq, unchanged (URLs, hashes, options, the Mozilla-license shared build), and exports `xcore::xcore` (static) and
INTERFACE targets `xcore::toml`, `xcore::json`, `xcore::cppzmq` carrying their SYSTEM include folders. wl-xeyes' top
level links these in place of its `_SOURCE_DIR` include lines; zstd, BLAKE3 and GoogleTest stay at the top. Warnings as
wl-xeyes' (`-Wall -Wextra -Wpedantic -Werror -ffp-contract=off`).

**Interfaces, produces:** every name of the moved files, in `xcore::`, unchanged in meaning; `xcore::version()`.
wl-xcamacq's tasks use: `Camera`, `SimCamera`, `Faults`, `Image`, `ImageHeader`, `CameraFacts`, `CameraReport`,
`CameraError`, `Clock`, `SteppedClock`, `real_clock()`, `Descriptor`, `pixel_bytes`; `ClockPair`, `RigClock`,
`CameraClock`, `Onward`, `RigTime`; `LabTime`, `LabClock`, `lab_time`, `lab_clock_state`; `Space`, `SpaceLimits`,
`Keep`, `room_in`; `Restarter`; `ConsoleSocket`, `Asked`, `one_msgpack_value`; `Wake`, `Queue`, `Newest`;
`ByteWriter`, `ByteReader`; `connected_udp`; `parsed_toml`; `Barcode`, `kErrorUnknown`.
`docs/xcore.md` lists them, says a change to `xcore` is made in wl-xeyes under its review and clean room, records the
branch point's SHA, and names welfare item 1's new paths.

**Tests** (wl-xeyes)
- **The whole suite, unchanged and green:** `git diff --diff-filter=MD main -- tests/ wl_xeyes/ tools/make_golden*.py`
  is empty (no test, golden file or Python module modified or deleted); `tools/make_golden.py --check` finds nothing;
  `ctest` and `pytest` pass; the full check passes on both compilers with the sanitizers.
- `test_the_moved_files_differ_only_in_names`: `tools/xcore_moved.py <branch point>` pairs each old file with its new
  one and, after mapping `namespace xeyes`→`xcore`, `xeyes::`→`xcore::` and include paths, finds them byte-identical,
  but for the lines this task lists (`kAnswerWithinS`, `Barcode`, `version()`). It prints each pair and each allowed line.
- `test_xcore_includes_nothing_of_the_tracker`: no file under `xcore/` includes `xeyes/` or a file outside `xcore/`.
- `test_xcore_builds_alone` (marked `long`, run in the full check): configures and builds `xcore/` by itself in a
  temporary folder, with no wl-xeyes target present.
- `test_xcore_and_xeyes_versions_are_one`: `xcore::version()`'s source and `project(wl_xeyes VERSION …)` agree.

**Welfare:** the restarter is welfare item 1's code. Its body moves byte-identical (shown by `xcore_moved.py`); its
review stays the PI's, at its new path; `src/xeyes_run.cpp` is not edited. The commit names welfare item 1.
**Docs (wl-xeyes):** `docs/xcore.md`; `docs/contracts/raw-video.md` and `time-messages.md` name their new header paths;
`CHECKPOINT.md`'s welfare items name the new paths; `CLEANROOM.md`, its row; `wl.yaml` unchanged.
**Then, in wl-xcamacq:** nothing until the merge; the SHA of wl-xeyes `main` after it is Task 3's pin.
**Commit:** `Move the shared lower layer into xcore, unchanged, for wl-xcamacq`

### Task 2: The skeleton, the signals message byte by byte, and the asks (§5, §10 step 2)

**Files:** create `CMakeLists.txt`, `pyproject.toml`, `wl_xcamacq/__init__.py` (`__version__ = "0.0.1"`),
`.github/workflows/ci.yml`, `tests/test_skeleton.py`, `docs/dependencies.md`, `tools/mutate.py` and
`tools/mutation_gate.py` (wl-xeyes' at its `main`, only the package's name changed); `docs/contracts/signals-message.md`,
`include/xcamacq/message.hpp`, `src/message.cpp`, `wl_xcamacq/message.py`, `tools/make_golden.py`,
`tests/golden/message-v1/`; `docs/asks/wl-xcon.md`, `wl-xpreproc.md`, `wl-xeyes.md`; tests `tests/test_message.py`,
`tests/cpp/message_test.cpp`. Modify `wl.yaml` (`publishes: behavior-signals`; `third_party` for the compiler, CMake,
GoogleTest, Python, numpy, pytest, coverage), `docs/backlog.md` (closes XA-002).

**The skeleton:** CMake as wl-xeyes' top level (C++20, `RelWithDebInfo` default, `XCAMACQ_SANITIZE`,
`XCAMACQ_SANITIZE_THREADS`, `XCAMACQ_GPU` OFF, GoogleTest 1.18.0 pinned by hash). `ci.yml` as wl-xeyes': a push runs one
job on `ubuntu-24.04` (configure, build, `ctest -LE gpu`, `pytest -q`); the full check, by hand, g++ with the sanitizers
and clang++. `test_skeleton.py`: versions are one; the manifest names the package; no file holds a home path, an
e-mail address or a retired navy (wl-xeyes' test's list; their hex values are not written in this plan, which the test scans).

**The message** (`docs/contracts/signals-message.md`). UDP, little-endian, at most 8192 bytes. Every message: a 32-byte
header.

| Header | Type | Meaning |
|---|---|---|
| 0 | 4 bytes | `XCSG` |
| 4 | u16 | format version, 1 |
| 6 | u8 | kind: 1 table, 2 pulses |
| 7 | u8 | records: 0 in a table; 1 or 2 in pulses, **newest first** |
| 8 | u32 | run number, drawn at random when the program starts |
| 12 | u32 | table id: CRC-32 (zlib's) of the table's JSON bytes; never 0 |
| 16 | i64 | time sent, ns, on the rig's clock (flag bit 0 off: this PC's monotonic clock) |
| 24 | u16 | sets per second, as set; 0 not stated |
| 26 | u16 | flags: bit 0, the rig's clock is trusted |
| 28 | u32 | bytes after the header |

**A table** is the header and UTF-8 JSON, at most 8160 bytes: `{"cameras": [{"slot", "role", "model", "keypoints":
[names]}] × 4, "pairs": [{"name", "slots", "points": [names]}], "signals": [names], "sound": [names]}`. Limits: 48
keypoints a camera, 2 pairs of at most 48 points, 64 signals, 32 sound features. It is sent at open, at every change,
and once a second.

**A pulse record**, given the table: 40 bytes, then the parts in table order.

| Offset | Type | Meaning |
|---|---|---|
| 0 | u64 | set: the behavior cameras' trigger, counted from the first aligned one (Call 8) |
| 8 | i64 | middle of the exposure, rig's clock, ns |
| 16 | u32 | its error, ± ns; 4294967295 unknown |
| 20 | u32 | lab time's error, ± ns; 4294967295 unknown |
| 24 | i64 | middle of the exposure, lab time, ns; 0 unknown |
| 32 | u16 | sets with no record since the last (skipped by pose, or lost); stops at 65535 |
| 34 | u8 | flags: bit 0, the time is arrival time; bit 1, sound placed by arrival |
| 35 | u8 | cameras whose frame is in the set: bit k for slot k |
| 36 | 4 × u8 | each slot's status: 0 measured, 1 no frame, 2 camera lost, 3 lamp wrong, 4 no model. A moved camera only warns (§7) |
| 40 | per camera, K × 3 × f32 | x, y (px), likelihood 0-1; **a slot whose status is not 0 has NaN, NaN, 0** |
| … | per pair, P × 3 × f32 | x, y, z, mm; NaN where not calibrated |
| … | per signal, u8, u8, u16 | state (0 off, 1 on, 2 not measured); why (0 none, 1 camera, 2 lamp, 3 model, 4 sound input, 5 not calibrated, 6 not set, 7 likelihood); changes, onsets plus ends this run, running over |
| … | per feature, f32 | NaN not measured |

**State 2 if and only if why is not 0.** A record's length is `40 + 12ΣK + 12ΣP + 4S + 4F`; the header's byte count must
equal `records × that`.

**Interfaces, produces:**
- Python (frozen dataclasses): `CameraEntry(slot, role, model, keypoints)`, `PairEntry(name, slots, points)`,
  `Table(cameras, pairs, signals, sound)`, `SignalState(state, why, changes)`, `Record(set, mid_rig_ns, rig_error_ns,
  mid_lab_ns, lab_error_ns, skipped, flags, present, status, keypoints, points3d, signals, sound)`, `Header(kind, run,
  table_id, sent_ns, rate_hz, flags)`; `State`, `Why`, `Status` (`IntEnum`); `table_id(table) -> int`;
  `pack_table(header, table) -> bytes`; `pack_pulses(header, table, records) -> bytes`; `unpack(data, tables:
  Mapping[int, Table]) -> Message`, raising `message.FormatError(str)`.
- `message.Reader()`: `accept(data: bytes) -> list[Record]`, the records not seen before, oldest first; it learns tables
  from table messages; `lost`, `restarts`, `unknown_table` (records whose table it does not hold: counted, never given).
  The reference for wl-xcon's reader.
- C++ `xcamacq::message`: `struct Table`; `struct SignalState { std::uint8_t state, why; std::uint16_t changes; }`;
  `enum class State`, `Why`, `Status : std::uint8_t` as above; `class Layout { explicit Layout(const Table&); std::size_t record_bytes()
  const noexcept; }`; `struct RecordView` (spans into storage the caller made at open);
  `std::size_t pack_pulses(const Layout&, const Header&, std::span<const RecordView> newest_first,
  std::span<std::byte> out) noexcept`, 0 if it does not fit or breaks a rule; `std::vector<std::byte>
  pack_table(const Header&, const Table&)` (at open only); `std::optional<Header> unpack_header(std::span<const
  std::byte>) noexcept`; `bool unpack_record(const Layout&, std::span<const std::byte>, std::size_t k, RecordView&)
  noexcept`. C++ writes bytes with its own little-endian helper here, so this task needs no `xcore`.

**Golden files:** `table_example` (4 cameras × 12 keypoints, 2 pairs × 0 points, 8 signals, 6 features), `one_set`,
`two_sets`, `camera_lost`, `each_why` (one signal per reason), `clock_unknown`, `skipped_saturated`, `largest` (every
limit at once: at most 8192 bytes).

**Tests**
- `test_golden_files_are_the_codes_own`: `make_golden.py --check` finds nothing; `largest.bin` ≤ 8192 bytes.
- `test_each_field_sits_at_its_documented_offset`: from the tables above, read by the test; changing one field changes
  only its own bytes.
- `test_python_and_cpp_read_each_others_bytes`: C++ unpacks and repacks every golden file to the same bytes.
- `test_not_measured_carries_its_reason`: state 2 with why 0, or state 0 or 1 with a why, raises; C++ returns 0.
- `test_a_lost_camera_cannot_carry_a_keypoint`: status not 0 beside a finite x raises.
- `test_damaged_messages_are_refused_never_misread`: every truncation of `two_sets`, a wrong magic, version 2, kind 3,
  0 and 3 records, a byte count that disagrees: each `FormatError`; 10,000 random buffers (seed 1) raise nothing else.
- `test_a_dropped_message_costs_nothing`: 1000 sets with every other message dropped: `Reader` gives all 1000 in order,
  `lost == 0`; two in a row dropped: `lost == 1`.
- `test_a_new_run_number_starts_over`; **`test_a_new_table_is_never_read_with_the_old`**: pulses under a table id the
  reader has not seen are counted in `unknown_table` and not given, until that table arrives.
- `message_test.cpp`: the same refusals; `pack_pulses` allocates nothing (a counting `operator new`).

**Asks** (each file: "Nothing here is done in <repo> by us", as wl-xeyes' are):
- `docs/asks/wl-xcon.md` part 1: adopt and then own the message; its reader, in the Rust trial engine where eye windows
  live (§5), empties the queue once per refresh without allocating, takes tables outside that loop, and is judged by the
  golden files against `message.Reader`; it answers time messages from this program as it does from wl-xeyes
  (wl-xeyes' `docs/contracts/time-messages.md`: it answers whoever asks).
- `docs/asks/wl-xpreproc.md` part 1 (closes XA-002 with the next): the behavior sidecar's amendment (§5: `trigger_source`
  `eyebox`; the cameras no longer free-run; the set number and each camera's trigger count are recorded); the folder name
  `xcamacq/`; whether it wants a signal's delay in the code stream (an escape) or reads frame times from our file (§5).
- `docs/asks/wl-xeyes.md`: `xcore` (Tasks 1 and 10); the eye box's four behavior triggers, every 10th pulse at 1000/s
  and every 5th at 500/s, running through a tracker restart (§3.3); both lamp sets switched with the session inside
  welfare item 2, each with its share of one budget (§3.2). Nothing here drives a lamp.
**Commit:** `Set up the build, and fix the signals message byte by byte with golden files`

### Task 3: Four cameras: simulated, played from footage, gathered into sets (§3.3, §4.1, §10 step 3)

**Files:** create `cameras/example.toml`, `rig/example.toml`, `tests/fixtures/cameras/small.toml` (192 × 120),
`include/xcamacq/rig.hpp`, `src/rig_file.cpp`, `include/xcamacq/frame.hpp`, `src/frame.cpp`,
`docs/contracts/frame-record.md`, `include/xcamacq/footage.hpp`, `src/footage_camera.cpp`, `src/lined_camera.cpp`,
`include/xcamacq/gather.hpp`, `src/gather.cpp`, `wl_xcamacq/frames.py`, `wl_xcamacq/simrig.py`, `tools/make_footage.py`,
`tests/golden/frame-v1/`; tests `tests/cpp/rig_test.cpp`, `frame_test.cpp`, `gather_test.cpp`, `tests/test_frames.py`,
`tests/test_simrig.py`. Modify `CMakeLists.txt` (the `FetchContent` of Call 1, at the SHA Task 1 merged), `pyproject.toml`
(dev: `wl-xeyes @ git+…@<the same SHA>`, numpy), `wl.yaml` (`requires: wl-xeyes`), `docs/dependencies.md`.

**The camera file** (`cameras/example.toml`, headed "AN EXAMPLE, NOT A CHOICE"): `name`, `width_px` 1920, `height_px`
1200, `rate_hz` 100, `exposure_ms` 2.0 (§4.2's ASSUMED), `bits` 8, `pixel_format` "mono8", `pixel_um`, `read_noise_e`,
`well_e`, `dn_per_e` (wl-xeyes' example's, marked so), `qe_940` 0.13 (the middle of §3.2's 11-15%), `barcode_line` 2,
`image_delay_ms` (optional). Every key but the last is required. **The rig file:** four `[[camera]]` with `slot` 0-3,
`role` one of `face_left`, `face_right`, `body_left`, `body_right`, `file`, `serial` ("" until chosen); `[[pair]]`
`face` (0, 1) and `body` (2, 3).

**`XCFR`, one frame's record** (`docs/contracts/frame-record.md`): wl-xeyes' raw video version 2 byte for byte (72-byte
header, then the pixels), but magic `XCFR`, version 1, and byte 6 the **slot**, 0-3 (any other refused).

**Interfaces, consumes:** Task 1's `xcore` names. **Produces:**
- `struct SlotFacts { int slot; std::string role; xcore::CameraFacts camera; double qe_940; int barcode_line; }`,
  `struct RigFacts { std::array<SlotFacts, 4> slots; std::vector<PairFacts> pairs; }`, `RigFacts load_rig(const
  std::string& path)`; throws `xcore::CameraError` naming the file and the missing key. The eye-only fields are NaN.
- `std::size_t pack_frame(std::uint8_t slot, const xcore::ImageHeader&, std::span<std::byte>) noexcept`;
  `std::optional<std::pair<std::uint8_t, xcore::ImageHeader>> unpack_frame(std::span<const std::byte>) noexcept`.
- `FootageCamera(std::string path, std::uint8_t slot, xcore::CameraFacts, bool paced, bool loop, xcore::Clock& =
  xcore::real_clock())`, an `xcore::Camera`: refuses a record of another slot, size or format; `Ended{"end of footage"}`.
- `LinedCamera(std::unique_ptr<xcore::Camera> inner, int barcode_line, std::uint64_t barcode_seed, std::uint64_t
  trigger_offset)`: sets the line's bit in `lines` and `lines_read` and `barcode`, from a fixed pseudo-random bit per
  trigger (splitmix64 of seed and trigger, lowest bit: a simulation, not the lab's code), and adds `trigger_offset` to
  `triggers`.
- `Gather(std::int64_t wait_ns, int barcode_line, GatherLimits{misaligned_of = 4, window = 64})`: `offer(int slot,
  const xcore::ImageHeader&, int ring_index, std::int64_t now)`; `ready(std::int64_t now) -> std::optional<SetFrames>`
  with `SetFrames{std::uint64_t set; std::uint8_t present; std::array<int, 4> ring_index;}`; `aligned(int slot)`;
  `counts() -> GatherCounts{sets, incomplete, misaligned, realigned}`; events by a callback set at construction.
  **Alignment (ours):** the first frame of the first slot is set 0. Any slot's frame joins the set whose newest arrival is
  within `wait_ns`, or waits for the next; two sets in a row agreeing fix the slot's offset (trigger count less set). A set
  is ready when all aligned slots are in it, or `wait_ns` after its first frame. Over the last `window` sets in which it
  was read, a slot whose barcode line disagreed with the others' more than `misaligned_of` times is `misaligned`: its
  frames are left out until it aligns again. Without the line read anywhere, rows say "aligned by arrival".
- `simrig.draw(script, rig, seconds, seed) -> SimRun` with per slot images (uint8), truth keypoints per set
  `(x, y, visible)`, truth signal states, and the acquisition card's channels (Task 7 fills sound). The puppet: a textured
  background with each keypoint a disc; `Script` events `raise_hand`, `mouth_open`, `tongue`, `move`, `camera_off`,
  `lamp_dim`, `mic_off`, `shake`, `blink`, each with times. `frames.write(path, slot, records)`, `frames.read(path)`.
- `tools/make_footage.py --from DIR --slot N --camera FILE --to FILE [--seconds S]`: a folder of 8-bit PGM images, any
  size and rate, to `XCFR` at the camera file's size (area-averaged) and rate, one record per trigger.

**Tests**
- `test_the_golden_frames_read_in_both_languages`: 3 frames of 192 × 120, byte for byte both ways; slot 4 refused.
- `a_missing_key_in_a_camera_file_is_named`; `no_camera_number_in_the_code`: building and running the suite with the
  small camera file changes no expected value but sizes.
- `every_back_end_keeps_the_interface`: xcore's suite pattern over `SimCamera`, `FootageCamera`, `LinedCamera`.
- **`test_a_camera_opened_late_joins_the_right_sets`**: slot 2 armed 1000 sets late with `trigger_offset` 12345: from its
  first aligned set on, every set's four frames carry the same truth trigger, for 10,000 sets.
- **`test_a_camera_one_trigger_behind_is_caught_by_the_barcode`**: slot 1's offset forced one off after alignment: it is
  `misaligned` within 64 sets, no set after that holds its misplaced frame, and it is realigned within 2 sets.
- `a_set_waits_no_longer_than_asked`: on a stepped clock, a slot whose frame never comes: the set is ready at exactly
  `wait_ns` after its first frame, with that slot absent.
- `four_simulated_cameras_stay_in_step`: 10 min at 100/s, `drop_every = 100` on slot 3: 60,000 sets, 600 incomplete,
  all on slot 3; nothing allocated after `arm` (a counting `operator new`).
- `test_footage_round_trip`: PGMs through `make_footage.py` and `FootageCamera`: the pixels as scaled, frame numbers and
  `camera_ns` at 10,000,000 ns apart at 100/s.
**Commit:** `Run four cameras, simulated or from footage, and gather each trigger's frames into one set`

### Task 4: Pose: the interface, the CPU stand-in, and the golden outputs (§4.3, §10 step 4)

**Files:** create `include/xcamacq/pose.hpp`, `src/pose_cpu.cpp`, `src/pose_truth.cpp`, `src/model_file.cpp`,
`src/postprocess.cpp`, `docs/contracts/model-folder.md`, `wl_xcamacq/poseref.py`, `tools/make_fixture_net.py`,
`tools/export_onnx.py`, `tests/golden/pose-v1/` (`model.onnx`, `model.json`, `inputs.bin`, `heatmaps.bin`,
`locrefs.bin`, `keypoints.json`), `docs/asks/wl-xeval.md`; tests `tests/cpp/pose_test.cpp`, `tests/test_pose.py`. ONNX
Runtime joins the dependencies (its C/C++ release for Linux x64 and macOS arm64, pinned by SHA-256; license from its own
files).

**Read first:** DeepLabCut 3's own source, for how its PyTorch models are fed (channels, scaling, normalization) and
how heatmaps and location refinements become keypoints and likelihoods. Cite the version, the files and the date in
`docs/contracts/model-folder.md`. Mark what could not be read UNVERIFIED. Read its license from its own files: **if it
is copyleft, stop before `tools/export_onnx.py` imports it and ask the PI** (the questions at the end).

**The model folder** (`docs/contracts/model-folder.md`): `model.onnx`; `model.json` with `name`, `version`, `animal` (an
animal ID, or `"shared"`), `starting_model` (its key in wl-xcon's `docs/references/library.bib`, per the PI's decision of
2026-12-19), `dlc_version`, `backbone`, `input_width`, `input_height`, `channels`, `mean`, `std`, `stride`,
`locref_scale`, and for each slot role its keypoint names; `engines/` (Task 5). Nothing in it defaults.

**Interfaces, produces:**
- `struct Keypoint { float x, y, likelihood; }`; `struct FrameRef { std::span<const std::uint8_t> pixels; std::uint16_t
  width = 0, height = 0; bool present = false; }`; `ModelFacts load_model(const std::string& dir)`, throws `PoseError`
  naming the field.
- `class Pose { virtual const ModelFacts& facts() const noexcept = 0; virtual void start() = 0; virtual bool
  run(std::uint64_t set, std::span<const FrameRef, 4> frames, std::span<Keypoint> out) noexcept = 0; }`. `out` holds
  every slot's keypoints in table order; an absent frame gives NaN, NaN, 0; `false` means it failed and `out` is all so.
  `start` allocates everything.
- `CpuPose(const std::string& model_dir, int threads)`: ONNX Runtime with outputs bound to buffers made in `start`. Not
  on the rig's live path; its header says so.
- `TruthPose(const std::string& truth_path, double noise_px, std::uint64_t seed)`: `simrig`'s truth plus Gaussian noise;
  likelihood 1 where visible, 0.05 where not (a simulation's numbers).
- `void preprocess(const FrameRef&, const ModelFacts&, std::span<float> out) noexcept`; `void
  to_keypoints(std::span<const float> heatmaps, std::span<const float> locrefs, const ModelFacts&, int slot,
  std::span<Keypoint> out) noexcept`; both as DeepLabCut 3 does them, as read.
- `poseref.preprocess(frame, facts)`, `poseref.keypoints(heatmaps, locrefs, facts, slot)`: numpy, the judge.
- `tools/make_fixture_net.py [--check]` (PyTorch, seed 0, dev machines only, skipped without torch): a small network of
  the operations DeepLabCut's heads use, batch 4, 3 × 64 × 96 in, writing `tests/golden/pose-v1/` from PyTorch's own
  outputs. `tools/export_onnx.py --model SNAPSHOT --to DIR --frames DIR`: a trained DeepLabCut 3 model to a model folder,
  and DeepLabCut's own keypoints on those frames to `dlc_keypoints.json`; if DeepLabCut gives no ONNX, the network is
  exported with `torch.onnx` and the folder says so (§4.3). Never in CI.

**Tests**
- `test_cpu_pose_matches_the_golden_network_outputs`: every heatmap and locref value within `1e-4 + 1e-3 × |PyTorch's|`.
- `test_cpp_and_python_make_the_same_keypoints`: from the golden heatmaps, ≤ 1e-4 px and ≤ 1e-6 in likelihood.
- `test_a_peak_placed_at_a_known_place_is_found_there`: synthetic heatmaps with one peak at 20 sub-cell places and the
  locrefs of known offsets: each keypoint where the cited formula puts it, within 1e-3 px.
- `test_preprocessing_matches_the_judge`: within 1e-6, at the fixture size and at the example camera's.
- `test_an_absent_frame_gives_nan_and_zero`; `test_a_model_folder_missing_a_field_is_refused_by_name`.
- `pose_test.cpp`: `truth_pose_adds_the_asked_noise` (σ within 5% of `noise_px` over 10,000 sets, seed 1);
  `truth_pose_allocates_nothing_after_start`.

**Ask, `docs/asks/wl-xeval.md`:** a trained model reaches the camera PC as a model folder of this contract, with
`dlc_keypoints.json` on 200 of its own held-out frames; frame picking, labeling and versions are wl-xeval's (§4.3).
**Commit:** `Turn four frames into keypoints behind one interface, judged against PyTorch's own outputs`

### Task 5: Pose on the GPU, and the tool that times it (§4.2, §4.3, §9 stage 0, §10 step 4)

**Files:** create `include/xcamacq/pose_trt.hpp`, `src/pose_trt.cpp`, `src/preprocess.cu`, `include/xcamacq/engine.hpp`,
`src/engine.cpp`, `src/engine_record.cpp`, `src/xcamacq_engine.cpp`, `src/xcamacq_measure.cpp`, `tools/measure_pose.py`,
`tools/make_timing_net.py`; tests `tests/cpp/pose_trt_test.cpp` (label `gpu`), `tests/cpp/engine_record_test.cpp`,
`tests/test_measure_pose.py`. Modify `CMakeLists.txt` (`XCAMACQ_GPU`: `find_package(CUDAToolkit REQUIRED)` and TensorRT
by `TensorRT_ROOT`, a configure error naming what is missing), `ci.yml` (a `gpu-build` job in the full check only:
NVIDIA's CUDA toolkit and TensorRT development packages for Ubuntu 24.04, versions read from NVIDIA's own pages and
pinned; builds with `XCAMACQ_GPU=ON`; runs `ctest -LE gpu`), `docs/dependencies.md`, `wl.yaml`.

**Interfaces, consumes:** Task 4's `Pose`, `ModelFacts`, `FrameRef`, `Keypoint`, `to_keypoints`. **Produces:**
- `struct EngineKey { std::string model_version, gpu, tensorrt, driver, cuda, precision; int input_width,
  input_height, batch; }`; `std::string file_name(const EngineKey&)`; `EngineKey key_here(const ModelFacts&,
  EngineChoice)` (GPU build only); `nlohmann::json describe(const EngineKey&)`. In the CPU build too, but `key_here`.
- `xcamacq-engine --model DIR --precision fp16|fp32 [--input WxH]`: builds the engine on this GPU into
  `DIR/engines/<file_name>.plan` with `<file_name>.json`, naming model, TensorRT, driver, CUDA, GPU, precision and input
  (§4.3). Never run during a session.
- `TensorRtPose(const std::string& model_dir, EngineChoice{precision, input_width, input_height}, int device = 0)`: a
  `Pose`; `start` loads the engine whose key matches here, or throws `PoseError("no engine for this model, TensorRT and
  driver: run xcamacq-engine")`. The four frames are copied to the GPU and preprocessed there, as `preprocess` does.
- `xcamacq-measure pose --engine cpu|tensorrt --model DIR --precision P --sets N --warmup W` and `xcamacq-measure match
  --engine cpu|tensorrt --model DIR --golden DIR`
  (later tasks add subcommands). In a CPU build, `--engine tensorrt` exits non-zero saying "built without XCAMACQ_GPU".
- `tools/measure_pose.py --machine LABEL [--stand-in cpu]`: the grid of Call 17, each backbone listed by
  `tools/make_timing_net.py --list` (the backbones of the starting models the PI named, each read from its own model
  card and cited), at the camera file's size, half and a third, FP16 and FP32, batch 4, 500 sets warm-up then 10,000. The
  record: label; GPU model, driver, CUDA, TensorRT, clocks as `nvidia-smi` reports them; model and backbone; input;
  precision; median, 99%, 99.9%, max, in ms; allocations after start in our threads.
- `tools/make_timing_net.py --backbone B --input WxH --to DIR`: an untrained network of that backbone and size (§9: timing
  does not depend on training), by DeepLabCut 3's own model builder if it allows, else a torchvision backbone with our
  head, and the folder says which.

**Tests**
- CPU build, CI: `engine_record_test.cpp`: `the_file_name_changes_with_each_part_of_the_key`; `describe` holds every
  field. **`test_a_gpu_back_end_in_a_cpu_build_refuses_by_name`**: `xcamacq-measure pose --engine tensorrt` and
  `xcamacq-track --pose tensorrt:…` exit non-zero naming `XCAMACQ_GPU`. `test_the_pose_record_says_what_ran`:
  `measure_pose.py --stand-in cpu` on the fixture for 200 sets writes a record with every field above, `GPU: none`, and
  the line "CPU stand-in: not a GPU number".
- GPU, label `gpu`, on the named machine: `trt_fp32_matches_the_golden_network_outputs` (Task 4's tolerance);
  `trt_fp16_difference_is_recorded` (the largest difference written, not judged: its tolerance is set in the stage 0
  record, §4.3); `an_engine_from_another_driver_is_refused_by_name`; `run_allocates_nothing_after_start`;
  `match_against_deeplabcut` (runs only with a model folder holding `dlc_keypoints.json`; reports the difference per
  keypoint for stage 0 to judge).

**Waits:** the measurement, and the TensorRT tests, need a named lab NVIDIA machine (the question at the end). Until
then their stage 0 lines read "waiting". A number from another GPU is indicative only: the go/no-go is repeated on rig 1's
5070 Ti before the cameras are ordered (§9).
**Commit:** `Run pose through TensorRT behind a build option, and build the tool that times it`

---

# Phase B: §10 steps 5 to 9

### Task 6: Encoding, and one-minute files (§3.5, §4.1, §5, §10 step 5)

**Files:** create `include/xcamacq/encode.hpp`, `src/encode_raw.cpp`, `src/encode_nvenc.cpp` (GPU only),
`include/xcamacq/minutes.hpp`, `src/minutes.cpp`, `docs/contracts/video-index.md`, `tools/measure_encode.py`; tests
`tests/cpp/encode_test.cpp`, `tests/cpp/nvenc_test.cpp` (label `gpu`), `tests/test_video.py`. FFmpeg's
`nv-codec-headers` join the GPU build (pinned by hash; license from its own files).

**Layout:** `video/<role>/<first set, 9 digits>.<hevc|h264|raw>`, its `.idx`, and `video/<role>/minutes.jsonl`. A file
holds the sets `[k × 60 × rate, (k + 1) × 60 × rate)`, so all four cameras cut at the same set. Each file begins with a
key frame; `video.gop` sets how often after (default 100).

**The index** (`docs/contracts/video-index.md`): a 32-byte head (`XCVI`, u16 version 1, u8 slot, u8 codec 0 raw 1 h264 2
hevc, u16 width, u16 height, u32 rate in mHz, 16 reserved) and **one 64-byte record per set of the file, frame or not**:
u64 set, u64 frame, u64 triggers, i64 camera_ns, i64 arrived_ns, u64 offset, u32 bytes, u16 lines, u16 lines_read, u8
flags (bit 0 key frame, bit 1 no frame, bit 2 dropped by the encoder), 7 reserved. `minutes.jsonl`, one line per closed
file: `file`, `first_set`, `last_set`, `frames`, `missing`, `first_lab_ns`, `last_lab_ns`, `lab_error_ns`, `clock` (xcore's
`lab_clock_state`), `bytes`, `crc32`, `codec`, `bitrate_mbps`, `gop`.

**Interfaces, produces:** `class Encoder { virtual void open(const StreamFacts&) = 0; virtual bool encode(const FrameRef&,
std::uint64_t set, Minutes&) noexcept = 0; virtual void close() = 0; }`; `RawEncoder`; `NvencEncoder` (GPU build: 8-bit
luma with flat chroma; refuses `bits` other than 8 by name); `Minutes(folder, role, slot, StreamFacts)`: `frame(...)`,
`missing(set)`, `close()`, writing on the writer thread, never waiting; a full queue drops the frame from the video,
marks it and counts it. Settings: `video.codec` (`hevc`), `video.bitrate_mbps` (50, ASSUMED, §3.5), `video.gop` (100).
`xcamacq-measure encode --camera FILE --minutes M`; `tools/measure_encode.py --machine LABEL`.

**Tests**
- `test_minute_files_cover_every_set_once`: 3.5 min at 100/s: per slot files at sets 0, 6000, 12000, 18000; every set
  0-20999 has exactly one index record per slot.
- `test_four_cameras_close_their_minutes_on_the_same_set`; `test_the_raw_stand_in_reads_back_bit_for_bit`.
- `test_a_dropped_frame_leaves_a_marked_gap`: `drop_every = 100` on slot 2: its index marks 210 "no frame", its video
  holds 20,790 frames.
- `test_a_slow_drive_never_slows_the_path`: the writer held 2 s: no set is late on the path; frames dropped by the
  encoder are marked and counted.
- `test_a_killed_writer_leaves_whole_minutes_readable`: killed at 10 random moments: every closed file reads and its CRC
  holds; the open one reads to its last whole record; `files.check` (Task 9) names it.
- `test_more_than_eight_bits_is_refused_by_name`.
- GPU, label `gpu`: `nvenc_opens_four_streams_at_the_camera_files_size`; `nvenc_files_decode_frame_for_frame` (with
  FFmpeg where the machine has it: as many frames as the index; PSNR against the source recorded, not judged: the
  bitrate is stage 1's).

**Waits:** NVENC's capacity for four streams at 2 MP and 100/s (§12 risk 4) needs the named machine, then the 5070 Ti.
**Commit:** `Encode each camera into one-minute files that all cut at the same set`

### Task 7: Signals and sound features, in simulation (§3.4, §4.4, §10 step 6)

**Files:** create `docs/contracts/signals.md`, `include/xcamacq/signals.hpp`, `src/signals.cpp`, `src/signals_file.cpp`,
`wl_xcamacq/signalsref.py`, `tests/fixtures/signals/example.toml` (§4.4's examples, **a fixture, not a list**),
`include/xcamacq/daq.hpp`, `src/daq_sim.cpp`, `src/daq_file.cpp`, `daq/example.toml`, `include/xcamacq/sound.hpp`,
`src/sound.cpp`, `wl_xcamacq/simsound.py`, `docs/asks/wl-xtasks.md`; tests `tests/test_signals.py`, `tests/test_sound.py`,
`tests/cpp/signals_test.cpp`, `daq_test.cpp`. Modify `docs/backlog.md` (XA-001 now waits on wl-xtasks' answer).

**Rule kinds** (`docs/contracts/signals.md`), each from a signal file and every number a console setting
(`signal.<name>.<key>`), none with a default: `inside` (a keypoint in a polygon, px, one slot); `apart` (two keypoints'
distance over a reference pair's, above a ratio); `seen` (a keypoint's likelihood at or above the floor); `present` (at
least a share of listed keypoints seen); `moving` (median speed of listed keypoints over `window_ms`, in reference
distances a second, above a setting); `sound` (a feature above a setting); `any` and `all` of other signals. Each has
`floor`, `on_after_ms`, `off_after_ms`. **Not measured** when any input is: its slot's status not 0 (no frame or camera
lost: why 1; lamp wrong: 2; no model: 3), a feature NaN (4, or 6 if its band is not set), a 3D input (5), or a likelihood below `floor` (7). The lowest
why wins. A not-measured stretch clears the hold: afterward a state needs its full `on_after_ms` or `off_after_ms` again.
`changes` counts every onset and end, each with its set.

**The acquisition card:** `daq/example.toml` ("AN EXAMPLE"): `rate_hz`, channels `MIC`, `MIC2`, `ACC`, `BARCODE_RAW`, volts
range, `delay_ms` (optional; until measured, sound is placed by arrival alone). `class Daq` as `xcore::Camera` is:
`open`, `arm`, `next(wait) -> std::variant<Block, Waited, Lost, Ended>`, `stop`; `SimDaq(blocks, Faults)`, `FileDaq(path)`
(float32 interleaved, its layout in the contract).

**Sound features**, per set from the samples whose placed time falls in that set's exposure, ± `sound.window_ms`:
`level_left`, `level_right` (RMS, dB re 1 V), `side` (left less right, dB), `band1_left`, `band1_right`, `band2_left`,
`band2_right` (power between `sound.bandN_low_hz` and `_high_hz`, dB; **unset: NaN, why 6**), `loudness` (the larger
level), `shaking` (ACC's RMS above `sound.shaking_high_pass_hz`). **The −5.0 V sentinel** (§3.4): a channel within
`sound.sentinel_tolerance_v` (0.05, ASSUMED) of −5.0 V for `sound.sentinel_hold_ms` (20, ASSUMED) is not measured until
it has been out of that band as long.

**Interfaces, produces:** `SignalSet load_signals(const std::string& path, const message::Table&)`, throws naming the
signal and key; `Signals(const SignalSet&)`: `step(std::uint64_t set, std::span<const Keypoint>,
std::span<const std::uint8_t, 4> status, std::span<const float> features, std::span<SignalState> out) noexcept`.
`Sound(const DaqFacts&, SoundSettings)`: `block(const Block&) noexcept`, `features(std::uint64_t set, std::int64_t
exposure_start_ns, std::int64_t exposure_end_ns, std::span<float> out) noexcept -> bool placed_by_arrival`.
`signalsref.step(...)`, the judge. `simsound.draw(script, daq, seconds, seed)` fills `SimRun`'s channels: noise, tones,
bursts, the sentinel, clipping.

**Tests**
- `test_each_rule_on_a_script`: each kind on `simrig` scripts at 100/s: on within `on_after_ms` + 1 set of its onset, off
  within `off_after_ms` + 1 set.
- **`test_a_gap_is_never_on_or_off`**: 30 sets below the floor inside an "on": those 30 are state 2, why 7; after, "on"
  again only after `on_after_ms`.
- `test_the_lowest_reason_wins`: a lost camera and a low likelihood at once give why 1.
- `test_every_change_is_counted`, a one-set "on" included; `test_cpp_and_python_agree_on_every_record`: 10 simulated
  minutes, identical states, whys and changes.
- `test_a_signal_file_missing_a_setting_is_refused_by_name`; `test_an_unset_band_is_not_measured_not_set`.
- `test_the_sentinel_is_not_measured`: MIC at −5.0 V for 1 s: its features NaN, sound signals why 4, MIC2's still measured.
- **`test_a_clipped_sound_is_not_the_sentinel`**: a burst clipped at −5.0 V for 5 ms is measured.
- `test_side_says_which_mic_is_louder`: left 6 dB louder gives `side` 6 ± 0.1 dB; `test_a_tone_in_band1`: a sine of
  amplitude A inside band 1 gives band power 10·log10(A²/2) ± 0.5 dB.
- `test_licking_seen_or_heard`: an `any` of a `seen` and a `sound` signal, on when either is.
- `daq_test.cpp`: the camera suite's cases over `SimDaq` and `FileDaq`; nothing allocated after `arm`.

**Ask, `docs/asks/wl-xtasks.md`** (XA-001): reserve a block of task-event codes (256-4095) for the named signals; each
code assigned as a signal is added, and each assignment seen by the PI (2026-12-19). **Not drinking:** add to
`docs/asks/wl-xcon.md`: it warns when a reward is followed by no "licking" within a setting; ordinary code (the PI).
**Commit:** `Judge named signals and sound features in simulation, and say why when they cannot be`

### Task 8: The program, and a whole simulated session (§4.2, §9 stage 0)

**Files:** create `include/xcamacq/track.hpp`, `src/track.cpp`, `include/xcamacq/sender.hpp`, `src/sender.cpp`,
`src/xcamacq_track.cpp`, `tests/cpp/allocations.cpp`, `no_alloc_test.cpp`, `track_test.cpp`, `wl_xcamacq/session.py`,
`tools/measure_path.py`; tests `tests/test_session.py`. Add to `docs/asks/wl-xcon.md`.

**Interfaces, consumes:** Tasks 1-7. **Produces:**
- `SignalSender(const std::string& address, const message::Header&, const message::Layout&)`: `send(const RecordView&,
  std::int64_t sent_ns) noexcept -> bool`, each message the newest and the one before; `table(const std::vector<std::byte>&)`;
  `new_run(std::uint32_t)`; `counts() -> {sent, refused, full, failed}`. Never blocks.
- `Track(TrackParts, TrackOptions)`, `start()`, `stop()`: one receive thread per camera into a ring of 8 frames made
  before `arm`; `Gather`; one pose thread taking **the newest ready set** (skipped sets counted and sent as `skipped`);
  one signals-and-send thread; one encoder feeder; one sound thread. The set's time: each slot's `xcore::CameraClock`,
  then `xcore::RigClock` and `lab_time`; the slot with the smallest stated error is used, and slots that disagree beyond
  their errors make the time unknown and an event.
- `xcamacq-track --rig FILE --cameras sim:DIR|footage:DIR --pose truth:FILE|cpu:DIR|tensorrt:DIR --signals FILE
  --daq sim:FILE|file:PATH|none --to HOST:PORT [--time HOST:PORT] [--clock real|stepped]`. Until Task 9, nothing is
  recorded but what Task 6 writes, when `--video FOLDER` is given.
- `session.run(script, seconds, pose="truth", seed) -> SessionResult`: draws the rig, runs the program, reads with
  `message.Reader`, and keeps the truth beside. wl-xeyes' `timepeer` stands in for wl-xcon's time answers.

**Tests**
- **`test_a_whole_simulated_session`**: 5 simulated minutes at 100/s on a stepped clock, `TruthPose` with 0.5 px noise,
  the fixture signals, every `Script` event once: every scripted onset and end is seen within its hold plus 1 set; every
  stretch with a camera off, a dim lamp or a dead mic is "not measured" with its why; no record is on or off inside one.
- `test_the_newest_set_first`: pose held for 5 sets: the next record is the newest set's, with `skipped == 4`.
- `test_times_are_on_the_rigs_clock`: against the time peer with a 3.7 s offset: each record's `mid_rig_ns` is within its
  stated error of the truth; without answers, flag 0 off and the record still goes.
- `test_a_lost_message_costs_nothing`: every other datagram dropped on the way: every record reaches the `Reader`.
- `test_the_cpu_stand_in_runs_the_session`: 20 s with `CpuPose` on the fixture model at the small camera's size: no
  record missing but those counted as skipped.
- `no_alloc_test.cpp`: 10,000 sets through `sim:` with `TruthPose`: 0 allocations in the path's threads after `arm`.
- `nothing_here_waits_for_the_link`: with nobody listening, every set still goes through, `failed` counts them.

**Waits:** a session through wl-xcon itself needs its reader (`docs/asks/wl-xcon.md` part 1); until then the stage 0 line
reads "waiting". **Ask, add:** the named signals usable in tasks by name, like eye windows; a check on a not-measured
signal says "not measured", never pass or fail, and the trial is marked run without it (§4.4); each onset and end strobed
from wl-xtasks' block at arrival, with the record's `changes` (§5).
**Commit:** `Run the cameras, pose, signals and sending as one program through a simulated session`

### Task 9: The files under `xcamacq/` (§5, §7, §10 step 7)

**Files:** create `include/xcamacq/record.hpp`, `src/record.cpp`, `include/xcamacq/version.hpp`, `src/version.cpp`
(with a commit file made at every build, as wl-xeyes' `cmake/commit.cmake` does), `wl_xcamacq/files.py`,
`docs/contracts/xcamacq-files.md`, `tests/golden/files-v1/` (a 2-second session), `tools/make_golden_session.py`,
`tools/measure_write.py`; tests `tests/cpp/record_test.cpp`, `tests/test_files.py`. Add to `docs/asks/wl-xpreproc.md`.
Modify `wl.yaml` (`publishes: xcamacq-files`).

**Read first:** `docs/asks/wl-xpreproc.md`, for any answer. **The contract holds**, in the session's `xcamacq/`:
`video/` (Task 6); `live.bin`, one fixed row per set, **skipped and incomplete ones included**: the record's fields, and
per slot frame, triggers, camera_ns, arrived_ns, exposure, lines, lines_read, gain, status, alignment; whether pose ran on
it; `live.json`, naming every column (type, offset, unit, clock), the table, rig, camera, acquisition-card and model
facts, settings, and `program` (this build's commit and version, xcore's SHA, libraries, and in a GPU build the GPU,
driver, CUDA and TensorRT); `signals.jsonl`, each change with its signal, state, why, change number, set and lab time;
`settings.jsonl` and `events.jsonl` (drops, restarts, alignments, mounts, model loads, warnings). The sidecar is written
from wl-xpreproc's answer only; **until it comes, `version` is 0 and there is no sidecar**.

**Interfaces, produces:** `Recorder(folder, RecorderFacts, xcore::SpaceLimits)`: `row(...)`, `change(...)`,
`setting(...)`, `event(...)`, `close()`, each handed to a writer thread, never waiting; a full queue is counted and an
event. xcore's `Space` with patches 0 and `Keep::full`: warn before the start and below `warn_hours` with the hours left;
when nothing fits, video stops and rows go on. `Program program()`. `xcamacq-track --record FOLDER`.
`files.open(folder) -> Session` with `rows`, `table`, `changes`, `settings`, `events`, `video(role)`, `check() -> list[str]`.

**Tests**
- `test_every_set_has_its_row`: 2 min at 100/s with drops, one camera dead for 10 s and pose held twice: 12,000 rows, sets
  0-11999, each missing frame and skipped set marked.
- `test_the_file_says_what_was_sent`: each sent record's fields are in its row, bit for bit.
- `test_the_json_describes_every_byte`: a reader built from `live.json` alone gives the same columns.
- `test_every_change_is_in_signals_jsonl`: as many lines as the final `changes`; each line's set and time are its row's.
- `test_a_killed_program_leaves_a_readable_session`: killed at 20 random moments: every whole row reads; `check` names
  what is cut. `test_a_closed_session_is_never_changed`.
- `test_the_drive_filling`: on a small disk image: the warning with hours left, then video stops, and rows go to the end.
- `test_the_golden_session_is_the_codes_own`.

**Ask, add to `docs/asks/wl-xpreproc.md`:** agree the rows and version 1 before it is frozen; build the reader against
`tests/golden/files-v1/`; place each signal event at its frame through `signals.jsonl` (§5); the sidecar's fields.
**Commit:** `Record every set, every change and the video's index for wl-xpreproc`

### Task 10: `xcore`, wave 2: the copy (§4.1, §10 step 7) — **wl-xeyes; needs the PI's yes before it starts**

**Before starting:** as Task 1, with Task 1 merged and no open wl-xeyes branch changing `src/copy.cpp`,
`include/xeyes/copy.hpp`, `src/held.hpp` or `src/storage_watch.*` (today `xy072-lamp-band` changes the first two).
Branch `xcore-2` off wl-xeyes `main`; its rules, not ours.

**What moves:** the lab storage's mark (`mark_lab_storage` and its check), the locks of `src/held.hpp` (with their own
error type in place of `RecordError`), `StorageWatch` (given the counting function in its `Options` in place of calling
`waiting_to_be_copied`), and **the copy of one file**: under a temporary name, synced, read back **from the destination**,
compared with a sum given or taken at the start, renamed, and only then the original removed, with an optional
transform both ways (wl-xeyes' packing). wl-xeyes keeps the walk over its recordings, the packing, `DONE` and
`session_over`. If the split cannot be made without changing what `xeyes-copy` does, stop and report.

**Interfaces, produces:** `xcore::copy_file(const CopyFile&) -> CopyOutcome` with `CopyFile{from_folder, name, to_folder,
std::optional<Sum> expected, const Transform* transform}` and `CopyOutcome{copied | stays | over, reason}`;
`xcore::LabStorage`; `xcore::holder_of`, `held_by_recorder`; `xcore::StorageWatch`. Written in `docs/xcore.md`.

**Tests:** wl-xeyes' suite unchanged and green, `tests/test_copy.py` among it (as Task 1); `xcore_moved.py` extended;
new `tests/cpp/xcore_copy_test.cpp`: `a_file_round_trips`, `a_damaged_copy_is_caught_and_the_original_stays`,
`killed_at_each_step_leaves_the_original_or_a_checked_copy`, `nothing_without_the_mark`, `refused_while_recorded`.
**Commit:** `Share the checked copy of one file through xcore, unchanged in what xeyes-copy does`

### Task 11: After the session: copy, read back, then remove (§5, §7)

**Files:** create `src/xcamacq_copy.cpp`, `tools/measure_copy.py`; tests `tests/test_copy.py`. Modify `CMakeLists.txt`
(the pin moves to Task 10's merge; the Python pin with it), `docs/contracts/xcamacq-files.md` (`DONE`).

**Interfaces, consumes:** Task 10's `copy_file`, `LabStorage`, locks. **Produces:** `xcamacq-copy --from FOLDER --to
FOLDER [--keep] [--session FOLDER]`: every closed video file and the rows, each checked from the destination against its
`minutes.jsonl` CRC or the rows' own sum; `DONE` once all of a session is whole there, in the shape wl-xeyes' contract
`docs/contracts/xeyes-files.md` gives wl-xpreproc's DoneMarker, until wl-xpreproc says otherwise. The re-encode for
keeping (§5 step 3) is not here: it waits for offline pose (`docs/backlog.md`).

**Tests:** `test_a_round_trip_is_bit_for_bit`; `test_a_copy_damaged_on_the_way_is_caught` (one bit changed at the
destination: the original stays, an event says so, the next try works); `test_nothing_is_removed_before_its_copy_is_checked`
(killed at each step in turn); `test_no_destination_keeps_everything`; `test_never_during_a_session`;
`test_done_is_written_once_and_last`.
**Commit:** `Copy each recording to the lab's storage and check it there before the original goes`

### Task 12: Control, pictures, models, mounts and the lamp check, and mock-ups (§3.2, §4.3, §5, §6, §8, §10 step 8)

> **Changed on 2026-12-24** by `docs/superpowers/plans/2026-12-24-behavior-page.md`: the mock-ups of "always" and "session" are
> its Task 5.

**Files:** create `include/xcamacq/control.hpp`, `src/control.cpp`, `include/xcamacq/preview.hpp`, `src/preview.cpp`,
`include/xcamacq/mounts.hpp`, `src/mounts.cpp`, `docs/contracts/control.md`, `tests/golden/control-v1/`,
`tools/make_golden_control.py`, `tools/make_mockups.py`, `docs/mockups/*.html`; tests `tests/test_control.py`,
`tests/test_mockups.py`, `tests/cpp/mounts_test.cpp`, `preview_test.cpp`. Add to `docs/asks/wl-xcon.md`.

**Interfaces, produces:** over xcore's `ConsoleSocket`, msgpack, `{"v": 1, "id", "do", ...}` → `{"v": 1, "id", "ok",
"why", ...}`. `do` is one of `facts, open, close, model, set, apply, mounts, reference, calibration, reopen, state`.
- `open {session, animal, folder}`, `close`; `model {animal}`: `models/<animal>/current`, or the shared model with the
  warning `not_own_model` (§4.3); **a model change sends the new table before any record under it**. `set` then
  `apply {at_set}` (settings take hold at one set for every thread).
- `mounts`: each slot's first second today against its reference (the median frame; normalized cross-correlation over
  shifts of ±`mounts.search_px`, 32): `moved` past `mounts.moved_px` (4) or below `mounts.alike` (0.8); all ASSUMED,
  all settings. `reference {confirm: true}` saves today's as the rig's, by a person only.
- **The lamp check** (§3.3): each slot's mean brightness in its middle against the reference's, below `lamp.low` (0.5)
  or above `lamp.high` (2.0) for 1 s (ASSUMED) makes its status "lamp wrong" and warns. **It reads; it never switches,
  raises or dims a lamp** (wl-xeyes' welfare item 2).
- `calibration`: `{"ok": false, "why": "no stereo yet: it comes with the bench plan"}`. `reopen {slot}`: §7, Call 16.
- `state`: §6's lists, with each warning's reason and since when.
- `Preview`: the four cameras, each shrunk to `preview.width` (320), at up to `preview.per_second` (25), lowered when the
  console falls behind; keypoints as numbers beside. Taken by its own thread from the rings; never from the path.

**Tests**
- `test_every_command_has_a_golden_pair`; `test_an_unknown_or_bad_request_gets_a_reason_never_silence`.
- `test_nothing_here_can_switch_a_lamp`: `facts` lists no lamp command, and `{"do": "lamp"}` is an unknown command.
- `test_a_setting_waits_for_apply`; **`test_a_model_change_sends_a_new_table_first`**: no record under the new table id
  reaches the reader before its table.
- `test_a_new_animal_gets_the_shared_model_and_the_warning`; `test_a_moved_camera_is_found`: shifted 10 px, moved; 1 px,
  not. `test_a_dim_lamp_makes_its_cameras_signals_not_measured`: brightness at 0.3 for 2 s: why 2, then measured again.
- `test_reopen_brings_a_lost_camera_back`; `pictures_never_slow_the_path`: with a reader that stopped, no set is late.

**Mock-ups:** static pages of §6's three places (always, setup, session) in the lab's colors by hex, with simulated
frames and keypoints; UTF-8 declared first; no overlapping or cut text at 1280 and 1920 wide, checked in a browser by
`test_mockups.py`. **They go to the PI; the pages are then wl-xcon's** (ask: open and close with the session, `reopen`
between trials while a camera is lost, the pages).
**Commit:** `Answer the console: commands, pictures, models, mounts, the lamp check, and mock-ups`

### Task 13: The state warnings (§4.5)

> **Changed on 2026-12-24** by `docs/superpowers/plans/2026-12-24-behavior-page.md`: `drowsy`, `agitated` and `looking_away` are
> its Task 3; `pose_slow` and `not_own_model` stay here.

**Files:** create `include/xcamacq/warnings.hpp`, `src/warnings.cpp`, `docs/contracts/warnings.md`,
`tests/fixtures/warnings/example.toml`; tests `tests/test_warnings.py`.

**Interfaces, produces:** `Warnings(const WarningSet&, AnimalUsual)`: `step(set, keypoints, status, features)` and
`shown() -> std::span<const Warning>` with `Warning{name, reason, since_set, since_lab_ns}`. Each warning is computed
continuously, shown through `state`, written to `events.jsonl` when it begins and ends, and **never acts**.
- `drowsy`: listed lid keypoints' opening, over a reference pair's distance, below a setting for `hold_s`.
- `agitated`: body movement and `shaking` against this animal's usual (median and spread from
  `animals/<id>/usual.json`, updated at `close`); with fewer than `usual.sessions` sessions kept, "not enough history".
- `looking_away`: "not measured: not calibrated" until stereo (Call 15).
- `pose_slow`: more than 1% of sets skipped in 10 s (§7); `not_own_model` (Task 12).

**Tests:** each warning on a script that should and one that should not raise it; `test_a_warning_says_why_and_since_when`;
`test_warnings_never_reach_the_signals` (with every warning on, the records are the same as without);
`test_a_new_animal_has_not_enough_history`.
**Commit:** `Warn of drowsiness, agitation and a slow pose, with the reason and since when`

### Task 14: When something fails (§7, §10 step 9)

**Files:** create `src/xcamacq_run.cpp`, `include/xcamacq/signs.hpp`, `src/signs.cpp`, `docs/contracts/faults.md`; tests
`tests/test_faults.py`.

**Interfaces, consumes:** xcore's `Restarter` (wl-xeyes' welfare item 1 code, used unchanged; here it restarts a
behavior program, which never pauses a session, and is not welfare-listed). **Produces:** `xcamacq-run`: starts
`xcamacq-track`, watches its signs (`Signs`: shared memory made by `xcamacq-run`, holding `alive_ns`, `sent_ns`, `set`),
restarts it at most 3 times in 10 minutes, then stays down and says why (§7). After a restart the session goes on in the
same folder, in new files numbered on, with a new run number. `docs/contracts/faults.md` says, for each fault, what
wl-xcon receives and what is true after.

**Tests**, each on the running program: `test_one_fault_each` over §7 but the calibration row: a camera lost (its signals
why 1, the rest recorded, `reopen` restores it); frames dropped and late (counted, never filled in); pose too slow (the
warning past 1%); killed; frozen (no record for 1 s: restarted); the link cut and back (recording goes on, the reader
counts the gap); drives filling; lab storage missing and a bad copy (Task 11); the mic at −5 V; a camera moved.
`test_the_fourth_stop_in_ten_minutes_stays_down`; `test_a_restart_never_reopens_a_closed_file`;
`test_no_fault_stops_a_session` (in every case, nothing but "not measured" reaches wl-xcon, and only a kill ends the
program with a session open).
**Commit:** `Restart after a fault without losing a file, and never stop a session`

### Task 15: The stage 0 gate (§9)

**Files:** create `tools/stage0.py`, `docs/measurements/simulation/<date>-stage-0.md`; tests `tests/test_stage0.py`.

`tools/stage0.py` runs §9's stage 0 row and writes the record, **each line pass, fail or waiting, never blank**:
1. a whole simulated session (Task 8), and the same with `CpuPose`;
2. a session from footage through the player (Task 3), on any 2 MP mono footage scaled to 100/s;
3. a whole wl-xcon session from recorded video: **waiting for wl-xcon's reader**;
4. pose matched to the golden outputs on the CPU (Task 4); on TensorRT, and against DeepLabCut's own keypoints, with the
   tolerance chosen (Task 5): **waiting for the named machine**;
5. pose time against §4.2's TARGET (Task 5) and NVENC on four streams (Task 6): **waiting for the named machine**; then
   the go/no-go on rig 1's 5070 Ti: **waiting, before the cameras are ordered**;
6. every fault (Task 14); 7. a recording copied, read back and checked (Task 11).

**Tests:** **`test_a_cpu_build_never_reports_a_gpu_line_passed`**: in a CPU build, lines 4 and 5 read "waiting" whatever
the rest does; `test_no_line_is_blank`. Then the full check, the whole-build review, and the merge ask. Deferred
findings go to `docs/backlog.md`.
**Commit:** `Run the stage 0 gate and record what still waits`

---

## Questions for the PI

1. **May we split the shared code out of the eye tracker's repository (Tasks 1 and 10)?** It moves the camera,
   clock, disk-space, restart and console-connection code into a library inside wl-xeyes, unchanged, so this system can
   use it. The eye tracker's tests must pass untouched. The second part, the after-session copy, comes later and is a
   deeper change.
2. **The eye tracker's restart code is part of its welfare item 1. May it move into the shared library unchanged?** It
   would stay welfare item 1, and any later change to it would come back to you. The behavior system would use it only
   to restart itself, which never pauses a session.
3. **The fix waiting for your welfare review (XY-076, the restart program's split wait): should the split wait for
   it, or go first?** The design said after. Going first means that fix is redone on the moved files.
4. **Which lab computer with an NVIDIA graphics card may run the pose-speed and video-encoding tests, and when?** The
   result counts as a first look; the decision is repeated on rig 1's own card before cameras are bought.
5. **NVIDIA's libraries (CUDA, TensorRT, the video encoder) are closed-source. The design lists them; may we take
   that as your yes?** They are used only in the build for the GPU, which CI does not run.
6. **If DeepLabCut's license turns out to be copyleft, may our model-export tool use it?** The tool runs offline on a
   lab machine and is never part of the live program.

## After this plan

The bench (stage 1) needs its own plan once a behavior camera is chosen: the Teledyne FLIR back end, triggers from the
eye box, the per-frame line state, 940 nm image quality at the lamps' share, the bitrate, the acquisition card, and
stereo calibration with "looking away". Nothing in this plan orders or chooses anything.
