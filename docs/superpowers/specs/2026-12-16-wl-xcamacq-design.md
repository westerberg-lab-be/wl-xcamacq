# wl-xcamacq, the rig's behavior-sensing system: design

> **The repository was named wl-xcamacq until 2026-12-23.** This dated document is left as written: read `xcamacq` in it
> as `xspectator`, in every name.

Status: **APPROVED by the PI on 2026-12-19** ("Approve, write the plan"), with his answers to §13 recorded
there and in `docs/decisions.md`. Written 2026-12-16 from his decisions of 2026-12-13 to 2026-12-16 and a
survey of behavior cameras, both kept in wl-xcon's working notes, and checked by a builder (six questions:
five settled as calls, marked "builder check Qn"; one added to §13).
Tags as in the wl-xeyes design: **[call]** an engineering choice of mine, ASSUMED, ARITHMETIC, UNVERIFIED,
TARGET (a goal, not a measurement). No timing below is a measurement.

## 1. What it is, and what success looks like

wl-xcamacq watches the animal in the chair rig with four cameras, two microphones and the accelerometer.
It does four things (PI, 2026-12-13):
- **records** the whole of every session, so pose can be extracted offline;
- **shows** the four cameras live, small, in wl-xcon's console;
- **tells the task**, within 50 ms, named signals about hands, mouth and face, body and presence, and
  sounds and shaking, plus the raw keypoints, so a task can react to them as it reacts to eye windows;
- **warns** a person on the console about the animal's state: eyes closed or drowsy, agitated, not
  drinking, looking away.

Scope: chair rigs only. The kiosk gets its own camera design later (PI).

**Success:** a whole session recorded and copied to lab storage with nothing lost unsaid; every named
signal reaching wl-xcon within 50 ms of the middle of its frame's exposure (TARGET, to be measured on rig 1,
trigger edge to arrival); offline pose from the recorded video matching live pose where both exist; and a
failure anywhere costing only "not measured", never a stopped session.

**Anti-goals.**
- It never stops or pauses a session, and never holds up the trial loop. Every fault warns and goes on.
- Its warnings never act on the animal (no reward, no stop).
- It never slows the eye tracker; it shares no process and no PC with it.

## 2. Approaches, and the choice

| | Approach | Trade-off |
|---|---|---|
| **A (chosen, PI 2026-12-16)** | Its own program and repository, **reusing wl-xeyes' camera, recording, storage, copying, clock, console-link and restart code as a shared library**; DeepLabCut models exported to TensorRT for live inference | One way of handling cameras and files in the lab; a fix lands in both; wl-xeyes' tests already cover that code. Cost: the shared code must be cut out of wl-xeyes into a library, and its eye-specific names generalized |
| B | NVIDIA DeepStream pipeline with a thin C++ control layer | Less of our own code for capture, encoding and inference, but a large outside framework, a camera plug-in to write, and a second way of recording files that wl-xpreproc must read |
| C | Extend wl-xeyes to run both camera sets | Least code, but it ties the eye tracker's 1000/s timing and its welfare-listed code to the behavior cameras and their GPU work |

## 3. Hardware

### 3.1 Cameras: open, they follow the eye-camera maker (PI)

Four mono cameras, about 2 MP (1920 × 1200 class), 8-bit, 100/s, 940 nm: face left and right, hands and
body left and right. The two body cameras frame the whole body down to the feet (PI). The maker is the eye
camera's maker (PI), so the camera is chosen after the eye camera (order by 29 Jan 2027). The survey's
routes:

| If the eye camera is | Behavior cameras | Into the camera PC |
|---|---|---|
| KAYA | 4 × Iron CoF 2011E, each on its own SFP+ fiber | one Komodo III Quad CoF card |
| XIMEA | 4 × xiX MX022RG-CM on copper to an xSWITCH box in the booth | one MTP fiber to one host adapter |
| other (Emergent breaks the rule) | 4 × EROS HE-2000-S, built-in LC fiber | one 4-port ConnectX-7 |

Load: 230 MB/s a camera, 0.92 GB/s for four (ARITHMETIC, survey). Every route needs camera power in the
booth, since the fiber carries none. The eye box, as camera hub, supplies it from mains (PI 2026-12-14).

Lenses and fields of view are chosen with the camera. A 940 nm band filter goes on each lens so the eye
tracker's 850 nm lamp does not glare into them **[call]**.

### 3.2 Lamps (940 nm), and the one IR budget

- Sealed hardware cap like the eye lamp; measured once below the eye-safety limits; set once at setup, never
  changed in a session; on only while a session runs (PI).
- **One budget for both lamps** (PI, WELFARE): eye 850 nm plus behavior 940 nm, measured at the eye with
  everything on. The combined dose plus its worst-case error (about 11 %) stays at or under the ICNIRP
  cornea and lens limit, so the combined reading may reach about 0.9 of it. Each lamp is sealed at its share.
  This changes wl-xeyes design §3.2 and its welfare item 2 (§13, asked with the lamp question).
- **The eye box switches both lamp sets** (PI 2026-12-14: the eye box is the camera hub). wl-xcamacq does not
  drive a lamp. It reads whether its lamps are on, and warns when its own images say the light is wrong.
  **[call]**: this keeps all lamp control in wl-xeyes, inside its welfare item 2.
- At 940 nm these sensors see about 11-15 % (survey, read from maker curves), so the lamps must be strong.
  The share of the budget they get is the risk in §12.

### 3.3 Timing: triggered by the eye box

- The eye box makes the behavior cameras' trigger in its own hardware: every 10th of its 1000/s pulses
  gives 100/s (PI). It keeps running through a tracker restart (PI), so wl-xcamacq keeps recording.
- At 500/s eye tracking the box divides by 5 instead, so the behavior cameras stay at 100/s **[call]**.
- **No link from the eye box to the camera PC [call, builder check Q1].** Only the eye PC reads the box.
  - **Placing frames:** each frame is placed by the barcode line's state, read by the camera on that frame. It also carries the camera's own frame number, trigger count and timestamp, all tied to lab time. The eye tracker's frames carry the same barcode, so wl-xpreproc joins the two on lab time. No eye-box pulse count is needed.
  - **Mid-session starts:** a camera opened partway through a session places itself by the barcode alone.
  - **Grouping for pose:** the four frames of one trigger are grouped by trigger count, since one line triggers all four.
  - **Needed of each camera:** reading an input line per frame (`ImageHeader.lines` in wl-xeyes). This is per maker and UNVERIFIED, so it is a question for the maker. If a camera cannot read it, BARCODE_RAW on the acquisition card and the camera's exposure output join them instead.
  - **Whether the lamps are on** is read from the images' own brightness, against the session's reference images, not from the box.
- Trigger levels go to the camera's input through the eye box (wl-xeyes design §3.3, item 2), extended to
  four more outputs, inside the booth.

### 3.4 Sound and shaking

The two mics (Earthworks M23, left and right) and the accelerometer go by fiber from the sensor hub in the booth to
the sync box, which makes them analog again (MIC, MIC2, ACC; −5.0 V means "not measured"). The neural recording card
(NI, the `nidq` file) records them on the lab clock; the sync box itself does not record them. (Corrected 2026-12-25
from wl-sync's design of 2026-12-14. Both mics are about 20 kHz wide by design; nothing is measured.)
- **The camera PC's copy:** the sync box's buffered copies of MIC, MIC2 and ACC on front-edge BNCs, plus
  BARCODE_RAW, into a small acquisition card in the camera PC: NI PCIe if a slot is free, else USB (MCC
  USB-1608GX unless NI confirms Linux USB support in writing) (PI, 2026-12-13).
- **Raw sound is kept twice** (PI, 2026-12-25). This card's raw samples of MIC, MIC2, ACC and BARCODE_RAW are saved
  too, by the recorder and never in the live path, with their scale beside them and −5.0 V left as it is. The
  recording card's file stays the main record; ours is for a session whose file is missing or damaged. A failed mic,
  hub or sync box is lost in both. About 1.4 GB an hour at 16 bits and an ASSUMED 50 kS/s a channel (ARITHMETIC).
- **The −5.0 V sentinel** is read as "not measured", never as a sound.
- **Option for the sensor-hub design [call, to raise there]:** a second fiber output from the hub straight to
  the camera PC would remove this card and its slot question.

### 3.5 The camera PC

From the rig-PC design, as changed 2026-12-16:
- **Case and power:** Sliger CX4170a (4U), Seasonic FOCUS PX-1000.
- **CPU, cooler and board:** Ryzen 9 9950X with a Noctua NH-D12L, no power cap; ASUS ProArt X870E-Creator.
- **GPU:** ASUS ProArt RTX 5070 Ti, for live inference and video encoding.

Cards:
- **Slot 1:** the GPU.
- **Slot 2:** the camera card (§3.1).
- **Third slot:** the fiber NIC carrying the direct link to the task PC and the 10G link to the lab. It is usable only if the CX4170a has an opening at board position 7, which Sliger must confirm.
- **Acquisition card:** USB, unless a slot is free (the Emergent route frees one).

Drives:
- One system drive, and video drives for a day.
- At an ASSUMED 50 Mb/s a camera, the four write 25 MB/s, about 90 GB an hour (ARITHMETIC). The bitrate is a setting, and the stage-1 quality check fixes it.

## 4. Software

### 4.1 Pieces

| Piece | Does | From |
|---|---|---|
| `camera` | One interface, back ends: simulated, file player, the maker's library | shared (wl-xeyes) |
| `encode` | Each camera's frames to a lossy, high-quality video file on the GPU (NVENC), one-minute files | new |
| `pose` | Four frames of one pulse in, keypoints with likelihoods out, through TensorRT | new |
| `stereo` | Per pair (face, body), 2D keypoints to 3D, when the pair is calibrated | new |
| `signals` | Keypoints and sound features to named signals, each with on, off or not measured | new |
| `sound` | The acquisition card's three channels to features: level per mic, side (left against right), licking and chewing bands, loudness, shaking | new |
| `state` | The console warnings: drowsy, agitated (against this animal's usual), not drinking, looking away | new |
| `send` | Fixed-size messages to wl-xcon on the direct link | shared pattern (wl-xeyes `send`) |
| `record`, `copy`, `space`, `storage_watch` | Files, the after-session copy with read-back, drive space | shared, generalized |
| `clock`, `lab_clock` | Lab time, and the camera clock tied to it | shared |
| `control`, `preview`, `restarter` | The console's commands, small pictures, restart by the system | shared |
| `mounts`, `calibrate` | Each camera against its saved reference image; stereo calibration and the per-session check | new |

**The shared library [call, builder check Q2]: the lower layer only. wl-xeyes' files and messages stay byte-identical.**
- **How it is shared:** wl-xeyes gains a library target, `xcore`, holding the shared rows above. wl-xcamacq builds wl-xeyes at a pinned commit (CMake `FetchContent`) and links `xcore`.
- **What is in `xcore`:**
  - the camera interface and its back ends;
  - the clocks (`clock`, `lab_clock`);
  - drive space and storage watch;
  - the send framing;
  - copy-with-read-back, without the lossless packing step, which becomes an option;
  - the restarter;
  - the control socket and preview publisher transport;
  - the TOML reader.
- **What wl-xcamacq writes itself:** its own recorder, control and preview logic. wl-xeyes' `Recorder`, `Control` and `Preview` are built around two eyes, the lamp and the motors, and stay in wl-xeyes.
- **`Eye` in the packed image header** stays as it is. wl-xcamacq writes `not_stated`, which `pack` must then accept for a non-eye role, a one-line change reviewed in wl-xeyes, or it keeps its own frame header.
- **Where changes go:** a change to `xcore` is made in wl-xeyes, under its tests and its clean-room rules. Its review is wl-xeyes' own.
- **What is not shared:** wl-xeyes' welfare-listed code, which is xeyes-run, the lamp and the motors. Neither is the eye-specific code (finder, validity, pair).

### 4.2 Threads, and the time from exposure to wl-xcon (TARGETS)

One receive thread per camera, one inference thread feeding the GPU, one signal-and-send thread, one encoder
feeder, and one writer per drive. Each runs on a reserved core where it is on the live path. All memory is
allocated before the first frame. Inference always takes the **newest** complete set of four. A skipped set
is counted, still encoded, and marked "late" live.

| Step (period 10 ms) | TARGET median / 99.9 % | Basis |
|---|---|---|
| Exposure, middle to end | 1 ms | ASSUMED 2 ms exposure |
| End of exposure to frame in memory | 3 / 6 ms | none; per camera, ask the maker |
| Pose, 4 frames, one batch | 12 / 20 ms | **none: the first stage-0 measurement** |
| Signals, stereo, pack, send, arrive | 1 / 3 ms | none |
| **Middle of exposure to wl-xcon** | **17 / 30 ms** | sum; leaves room inside 50 ms for the task's next refresh |

If pose cannot meet it, in order: smaller input images, a lighter backbone, then two models (face and
body) on separate streams **[call]**.

### 4.3 Pose

- **Tool and models:** DeepLabCut (PI). One model per animal, loaded by animal ID, its version recorded (PI). A new animal starts from a shared model, with a console warning that it is not the animal's own (PI).
- **Keypoints:**
  - face and eye region, including the ears;
  - mouth and tongue;
  - arms and upper body;
  - hands as a whole, at the wrist and hand, not fingers;
  - legs and lower body (PI).
- **Training is not here.** It runs on a lab GPU machine, in wl-xeval. Frames are picked automatically from early sessions and labeled by a lab member in DeepLabCut's tool. The model is checked, versioned and copied to the camera PC (PI).
- **Live export (UNVERIFIED, first job):** DeepLabCut 3's PyTorch model, then ONNX, then a TensorRT engine built on the camera PC's GPU. The engine is rebuilt when the model, TensorRT or the driver changes, and the record names all three.
  - If DeepLabCut's export does not give ONNX directly, we export the PyTorch network ourselves.
  - A test checks that the live keypoints match DeepLabCut's own on the same frames, within a tolerance set in stage 0.
- **One trained model is used offline and live** (PI). Offline, DeepLabCut runs it on the recorded video before any smaller re-encode.

### 4.4 Named signals

Each signal is computed per pulse and is **on**, **off** or **not measured**. Thresholds and durations are
console settings (PI; everything adjustable). Tasks use them by name, like eye windows.

Starting list, to settle with the PI when tasks need them:
- **From video:**
  - hand raised (left, right);
  - hand at the lever or touch area;
  - mouth open;
  - licking (tongue seen);
  - face toward the screen;
  - present (body in view);
  - moving (body keypoints faster than a setting).
- **From sound and the accelerometer:**
  - vocalization, and from which side;
  - licking or chewing sound;
  - loud room noise;
  - rig sound heard;
  - shaking.

A signal whose inputs are below their likelihood setting, or whose camera, mic or lamp is out, is **not
measured**. A task check that depends on it says "not measured", never pass or fail. The trial is marked as
run without it (PI).

### 4.5 State warnings

The four warnings (PI) are computed continuously and shown on the console with the reason and since when. They
never act.
- **Eyes closed or drowsy:** lids from the face cameras, held longer than a setting.
- **Agitated:** body movement and shaking against this animal's own usual level, kept per animal.
- **Not drinking:** judged in **wl-xcon**, not here **[call, builder check Q4]**. wl-xcon knows when each reward was given. wl-xcamacq sends only "licking" (seen and heard), and wl-xcon warns when a reward is followed by no licking within a setting. So the code that touches fluid tracking sits beside wl-xcon's welfare modules, and whether it joins the list is the PI's question (§13).
- **Rig sound heard** is reported as heard. Matching it to a sound wl-xcon commanded is wl-xcon's.
- **Looking away:** face or head turned from the screen. Where the animal is looking is the eye tracker's. The screen's place is fixed per rig, and the stereo calibration includes points on it (§8).

**Nothing comes from wl-xcon during a session but control** **[call]**. Everything that needs task events (rewards, commanded sounds) is judged in wl-xcon from wl-xcamacq's signals.

## 5. Interfaces

**Live signal to wl-xcon.**
- **Format and transport:** wl-xcon owns the format, as it does for the eye samples. Fixed-size binary messages go over plain UDP on the direct fiber link. Each message repeats the previous one, so one lost message costs nothing **[call]**.
- **Per pulse:**
  - format version and model version per camera;
  - pulse count, mid-exposure lab time and its error, and time sent;
  - per camera, each keypoint's x, y and likelihood;
  - per pair, 3D points where calibrated;
  - each named signal's state;
  - sound features.
- **Size:** about 2 KB at 30 keypoints (ARITHMETIC).
- **Keypoint names and count are not fixed in the format [call, builder check Q6].** At session open, wl-xcamacq sends a table of the loaded model's keypoints per camera, and each message's rows follow it. The format then survives a change of keypoint list or of model layout.
- **wl-xcon's side:** it empties the queue once per refresh without allocating.
  - The reader, the signals-as-windows and the "not measured" rule live wherever wl-xcon's eye windows live. After the Rust trial-engine brainstorm, that is the Rust engine.
  - Until then only the format and its golden files are built, so the reader is written once **[call, builder check Q3]**.

**Event codes.**
- **What is strobed:** each named signal's onset and end are strobed as event codes (PI). They are task events (256-4095), which wl-xtasks allocates (wl-xpreproc `contracts/events.py`, ADR-0007), so a block is requested there (§13).
- **The delay:** wl-xcon strobes a code when the message arrives, which is after the frame. The exact frame time is in this system's own file under the same onset number **[call]**, so wl-xpreproc can place the event at the frame. Whether wl-xpreproc wants the delay in the code stream instead (an escape) is asked there.

**Control.** ZeroMQ request and reply with msgpack, like wl-xeyes:
- open and close the session (number, animal, folder);
- load the animal's model;
- settings;
- check the mounts;
- run the calibration check.

It is started and stopped with the session from wl-xcon's console. The camera PC needs no screen or login in normal use (PI). The system starts the program with the PC and restarts it if it stops.

**Pictures.** All four cameras small in a grid, aiming for 25/s and lowered if the console cannot keep up (PI). The keypoints are sent as numbers, and the console draws them. Pictures never take time from the live path.

**Files** in the session's folder under `xcamacq/` (name to agree with wl-xpreproc):
- `video/<camera>/`: one-minute lossy files, each with first and last frame, lab times, clock state and checksum.
- `live.bin` / `live.json`: one row per pulse with every frame's numbers, keypoints, signals and sound features. Never changed after closing.
- `signals.jsonl`: each onset and end with its pulse and frame time.
- `settings.jsonl`, `events.jsonl`: changes, drops, restarts, mount and calibration checks, model versions.
- **The sidecar** follows wl-xpreproc's `behavior_camera_sidecar.json`, which needs an amendment: `trigger_source` becomes `eyebox`, where it now says `syncbox`, and the cameras no longer free-run (wl-xpreproc `hardware-checks.md` #32).

**After the session** (PI), like the eye video:
1. Copy to lab storage, in wl-xpreproc's format.
2. Read back and compare, then remove from the camera PC.
3. **The full video is kept forever as recorded, on two tapes; there is no smaller re-encode** (PI, 2026-12-25).
4. **A session's setting `behavior_video` can turn that off** (`original`, the usual, or `minimal`; fixed by wl-xcon when
   the session opens). At `minimal` the full video is deleted after two weeks, and only once the offline pass has finished
   and all its products are verified on both tapes; else it stays, with a warning. Afterwards no better pose model can be
   run on it. With the setting missing or unreadable, nothing is deleted. Sessions recorded before an animal has its own
   pose model keep their video whatever the setting: the model is trained on them.
5. **Kept forever either way:** live and offline keypoints, 3D points, the head's place and angles with their errors,
   named signals, sound features, raw sound, each picture's own record (set number, times, barcode state), settings and
   events, the models, the calibration and the head shape used; and, made offline from the full video, a tiny video of
   each camera, one full-size image a camera every 10 s, and how much each region moved in each image.

The rules are wl-xsavefile's, in its storage design of 2026-12-25 (`docs/superpowers/specs/2026-12-25-storage-and-tape-design.md`
there, §4, §7, §9; approved by the PI, as its session reports). At `original` the video leaves the storage server after a
month, once both tapes are good, without waiting for the offline pass; it is restored if the pass comes later. The offline
pass is wl-xgameover's (named wl-xeval until 2026-12-25, and so elsewhere in this document). This program records the full video either way.

**What each neighbor must change**

| Who | What |
|---|---|
| wl-xeyes | Cut `xcore` out as a library; the eye box's four behavior triggers and both lamp sets; the shared IR budget in §3.2 and welfare item 2 |
| wl-xcon | The message format and reader; named signals usable in tasks like windows; strobing their codes; console pages (status, grid, warnings, settings); the 'not measured' rule in checks |
| wl-xpreproc | A reader for `xcamacq/`; the sidecar amendment (eye box trigger, pulse count); placing signal events at their frames |
| wl-xtasks | A block of task-event codes for the named signals (§13) |
| wl-xeval | DeepLabCut training, frame picking, model versions, the copy to the camera PC |
| wl-sync | Nothing new: the BNC copies of MIC, MIC2, ACC and BARCODE_RAW are in rev B |
| sensor hub | Consider a direct fiber output to the camera PC (§3.4) |

## 6. What the console shows

- **Always:** the grid with keypoints drawn; each camera's lost-frame percent in the last 10 s; the age of the newest result; which model is loaded, and the warning if it is not the animal's own.
- **Setup:** each camera against its reference image, with "moved" marked; lamp state; calibration date and check result.
- **Session:** each named signal's state and how often it was "not measured"; the state warnings; the hours of video the drives still hold; files waiting for lab storage.

## 7. When something fails

All of these warn and go on (PI); none stops a session.

| Fault | What happens |
|---|---|
| A camera lost | Its signals become "not measured"; it is reopened between trials; recording of the rest goes on |
| Frames dropped or late | Counted and marked, never filled in |
| Pose too slow | The newest set is taken; skipped sets are counted; over 1 % in 10 s warns |
| Program stopped | Restarted by the system; signals "not measured" meanwhile; after 3 restarts in 10 minutes it stays down and says so **[call]** |
| Link to wl-xcon cut | Signals "not measured" in wl-xcon; recording goes on |
| Drives filling | Warned before the session with the hours left; when nothing fits, video stops and the rows continue |
| Lab storage missing or a copy that does not match | Files stay; warn; try again; nothing is deleted until its copy is checked |
| Mic or accelerometer at −5.0 V | Its sound signals "not measured" |
| A camera moved | Warn at the session check, with the reference image beside today's |
| Calibration check fails | 3D and the signals that need it become "not measured"; recalibration is asked for |

## 8. Calibration and mounts (PI)

- **Mounts:** fixed and marked on the rig frame, not the chair, and set once per rig. Each session's first frames are checked against a saved reference image, and a moved camera warns.
- **Stereo calibration:** full, per pair, at setup, stored per rig with a version. A quick automatic check runs each session from fixed rig points in view. It is rechecked weekly, and a full recalibration is done when the check fails.

## 9. Testing, in stages

| Stage | Work | Go only if |
|---|---|---|
| 0. No cameras | Simulated cameras and file player; a whole wl-xcon session from recorded video; **TensorRT pose time on a lab NVIDIA GPU, named** (the first measurement), with an untrained network of the intended backbone and input size, since timing does not depend on training; NVENC on four streams at 2 MP and 100/s (capacity UNVERIFIED); faults injected; copy and check. **[call, builder check Q5]:** a number from another GPU is indicative only, so the go/no-go is repeated on rig 1's 5070 Ti before the cameras are ordered. Video for the player: any 2 MP mono footage scaled to 100/s; real 940 nm macaque video comes at stage 1 | §4.2's targets look reachable on the measured numbers, or the PI accepts the fallback |
| 1. Bench, cameras | Trigger from an eye box; levels; per-frame line state; 940 nm image quality at the lamps' share; the bitrate that keeps offline pose equal to pose on raw frames | Offline pose on the encoded video within the tolerance of pose on raw frames |
| 2. Rig, no animal | Trigger edge to arrival in wl-xcon, measured; 4 h recording and the night's copy; mounts and stereo calibration | The 50 ms TARGET met, or the PI accepts the measured one; welfare items reviewed |
| 3. Animal | First sessions labeled for the animal's model; signals switched on as the model passes its check | Model checked per animal |

## 10. Build order

These can start now, without hardware:
1. `xcore` out of wl-xeyes, with wl-xeyes' suite green.
2. The message format and wl-xcon's reader, with golden files.
3. Simulated cameras and the file player for four cameras.
4. The DeepLabCut-to-TensorRT path, with the match test and pose time measured.
5. NVENC encoding and one-minute files.
6. Signals and sound features in simulation.
7. Files agreed with wl-xpreproc, and its reader.
8. Console pages, after mock-ups.
9. Faults and restart.

Steps 1 to 4 come first. Cameras, the lens, the acquisition card and the eye box's outputs wait for the eye camera's maker.

## 11. Repository, language, license

- **Repository:** wl-xcamacq, public, created 2026-12-19 on the PI's yes (§13).
- **Languages:** C++ for the live path, like wl-xeyes (PI). Python only offline, in wl-xeval.
- **License:** Apache-2.0, like wl-xeyes **[call]**.
- **Dependencies to enter in the inventory with their licenses:**
  - CUDA, TensorRT and the NVENC interface (NVIDIA's own licenses);
  - the camera maker's library;
  - the acquisition card's library (NI-DAQmx or uldaq);
  - DeepLabCut, offline only (license to confirm).

## 12. Risks, worst first

1. **Pose time is unmeasured.** Four 2 MP frames at 100/s through a DeepLabCut network on one 5070 Ti may not fit 20 ms. Stage 0 measures it first; §4.2 has the fallbacks.
2. **940 nm light against the shared IR budget.** The sensors see 11-15 % at 940 nm, and the behavior lamps get only a share of the 0.9. Images may be too dark at 100/s. Get each camera's EMVA 1288 QE at 940 nm before choosing the camera.
3. **The DeepLabCut export path** (UNVERIFIED).
4. **NVENC capacity** for four streams at 2 MP and 100/s on this GPU (UNVERIFIED).
5. **Slots:** GPU, camera card and fiber NIC fill the board, so the acquisition card goes on USB unless the Emergent route is taken.
6. **The camera maker follows the eye camera,** so lenses, fields of view and trigger levels wait for that choice.
7. **Cutting `xcore` out of wl-xeyes** while its Linux branch and supervisor fix are in flight. It starts after those merge.

## 13. Questions for the PI, and his answers

1. **Welfare:**
   - The behavior lamps' on and off follows the session, switched by the eye box inside wl-xeyes' welfare item 2, with the shared budget's shares. Is that the right place?
   - Does "not drinking", which only warns, join the welfare list?
2. **Repository:** create wl-xcamacq, public, Apache-2.0?
3. **Event codes:** may we ask wl-xtasks for a block of task-event codes for the named signals? It is curated with you.
4. **The named-signal list** in §4.4: keep as a starting list, or settle it with the first task that needs it?
5. **The shared starting model** (§4.3), which a new animal uses until its own exists. May it start from a public pretrained model (DeepLabCut's SuperAnimal family, or one trained on the MacaquePose set), cited in the library? Or should the first one be trained on our own animals' labels only? This decides whether the first live signals need weeks of labeling first. The exact keypoints within the regions you named are settled with you when wl-xeval's training is designed.

### Answers (the PI, 2026-12-19, in the question dialog)
1. Behavior lamps: "Yes, under the eye lamp's rules" -- switched by the eye box, inside wl-xeyes welfare item 2, one shared budget.
   "Not drinking": "No, ordinary code" -- it only warns; not welfare-listed.
2. Repository: "Public, Apache-2.0" (created 2026-12-19).
3. Event codes: "Yes, reserve a block" -- wl-xtasks is asked for a block, codes assigned as signals are added, each assignment seen by the PI.
4. Named signals: "Settle with the first task" -- §4.4's list is an example; the real list is decided with the PI when a task needs it.
5. Starting model: "Start from a public model" (SuperAnimal family or MacaquePose-trained, cited in the library); own labels refine it per animal.

The design as a whole: "Approve, write the plan" (2026-12-19).
