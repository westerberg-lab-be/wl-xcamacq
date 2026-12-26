# Head tracking without a head post: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
> The PI's process rule governs (2026-11-07): **a fresh builder per task, no per-task review, one whole-build review at
> the end.** A builder sees its own task, everything above Task 1, the spec, and earlier tasks' Interfaces.

**Status: approved by the PI 2026-12-24, Tasks 1 to 9 to build now; Task 10's row only after the yes to its sketch.**

**Goal:** from simulated pictures of a head that moves freely, its position and angles with an honest error, and the named
signals a task can use, in messages wl-xcon can build its reader on.

**Architecture:** the message, rig and page formats go from four cameras to five. A calibration file puts all cameras in one
frame of the rig; a head shape file holds an animal's steady points in 3D. For each set, `HeadFit` places the shape so that it
matches the points the cameras saw, and `Signals` reads the result. Python tools make the two files. A simulated head with
known position and angles judges everything.

**Tech Stack:** C++20, nlohmann/json, toml++, GoogleTest; Python ≥3.11, numpy, pytest. Added: OpenCV
(`opencv-python-headless`, Task 8 only, offline, never in the camera program).

**Spec:** `docs/superpowers/specs/2026-12-24-head-tracking-design.md`, approved 2026-12-24 (§N below).

## Order

| Task | Needs | May run beside | Waits on something outside |
|---|---|---|---|
| 1 Five cameras and the signals message, version 2 | the behavior page's review fixes merged | | |
| 2 The rig file and simulated rig: five cameras, not due, blocked | 1 | 3 | |
| 3 The page message and page program: five cameras | 1 | 2, 4 | |
| 4 One calibration, and 3D points from it | 1 | 3 | |
| 5 The simulated head, and the head shape | 4 | 3 | |
| 6 The fit | 5 | 3, 8 | |
| 7 The head's signals, and looking away | 6 | 8 | |
| 8 Making a calibration from pictures of a board | 4 | 5, 6, 7 | |
| 9 A whole simulated session, and the record of its errors | 7, 8 | 10 | |
| 10 The page's head row: a sketch, then the row | 3, 7 | 9 | **the PI's yes to the sketch**, before the row |
| 11 The summary for training | 9 | | The files: the build plan's Task 9 |

The build plan of 2026-12-19 takes over what changes: its Tasks 3, 6, 8 and 9 are for five cameras, with "not due" and "blocked".

## Global Constraints
- The build plan's Global Constraints hold, its commit chain included. **Clean room:** nobody opens, fetches or searches
  OpenIris or OpenIrisDPI material, any `CLEANROOM.md`, or `wl_xgaze/bridge.py`. wl-xcon and wl-xgaze are not opened.
- **No rough angle passes for a good one.** Every angle and place carries its error. What cannot be worked out is "not
  measured" with its reason, never the last value and never 0.
- **It is a head direction.** No name, field or text calls it gaze.
- **Nothing here switches a lamp, gives a reward or stops anything** (§3, §5). No task here touches welfare-listed code.
- **Every number is a setting, refused by name when missing.** Fixture values are marked ASSUMED.
- One frame everywhere (§4): x to the animal's left, y up, z to the screen, mm, right-handed. Angles in degrees: turn positive
  to its left, nod positive up, tilt positive toward its right shoulder; `R = Ry(turn) Rx(-nod) Rz(tilt)`, a point of the shape at
  `R p + t`.
- `HeadFit::fit`, `Calibration`'s functions and `Signals::step` run on the fast path: no allocation after open, no lock, no file, a
  fixed most number of rounds. C++ is judged set by set by a Python reference through `xspectator_replay`.
- US English. Public repository: no names, machines, addresses, and no real animal's shape or picture. Never stash, never
  push, never run the mutation tools locally. No timing claim without a measurement.

## Review Focus
1. **A mirrored world.** A left-handed step anywhere gives believable, wrong angles. Task 4's
   `test_a_point_to_the_animals_left_is_seen_there`, Task 6's `test_each_angle_has_the_sign_the_design_says`.
2. **The flipped face.** Few, nearly flat points fit two poses. Task 6's `test_two_poses_that_fit_alike_are_not_measured`.
3. **An error too small.** A confident wrong angle is worse than none. Task 9's `test_the_claimed_errors_hold`.
4. **A camera that was moved, or a calibration of other cameras.** Task 4's `test_a_calibration_of_another_rig_is_refused`.
5. **A body camera at half rate.** Every second set it is not due; its signals must neither blink nor count as lost. Task 2's
   `test_a_camera_not_due_keeps_its_signals`.

## Calls (mine; the PI or a later finding may change them)
1. The front camera is slot 4, role `face_front`; slots 0 to 3 stay as they are.
2. Reasons 8 (no data) and 9 (learning its usual) belong to the page message. New reasons are therefore 10 `blocked` and 11
   `too_rough`, in both messages. New statuses: 5 `not_due`, 6 `blocked`.
3. Version 1 of the signals message and of the page message had no reader outside this repository. Version 2 replaces them; nothing
   reads both.
4. No new library in the camera program: the fit needs only a 6 x 6 solve, written here.
5. Marking points on a scan is a later tool, agreed with wl-xeval. Here the marked points come in as a file.

---

### Task 1: Five cameras and the signals message, version 2 (§7)

**Files:** modify `docs/contracts/signals-message.md`, `include/xspectator/message.hpp`, `src/message.cpp`,
`wl_xspectator/message.py`, `tools/make_golden.py`, every user of `kSlots`/`SLOTS` and of `span<..., 4>`, `docs/asks/wl-xcon.md`,
`docs/asks/wl-xpreproc.md`. Create `tests/golden/message-v2/`; remove `message-v1/`. Tests: `tests/test_message.py`,
`tests/cpp/message_test.cpp`.

**Produces:** `kVersion` 2, `kSlots` 5, `kMaxKeypoints` 36, `kRecordFixedBytes` 100. Offsets 0 to 35 stay; `present` uses bits 0 to 4;
`status` is 5 x u8 at 36, then 3 zero bytes; at 44 the head:

| Offset | Field | Type | Meaning |
|---|---|---|---|
| 44 | `head_state` | u8 | 0 measured, 2 not measured |
| 45 | `head_why` | u8 | a `Why`; 0 exactly when measured |
| 46 | `head_flags` | u8 | bit 0: the head shape is provisional |
| 47 | `head_cameras` | u8 | bit k: slot k's points were used |
| 48 | `head_used` | u8 | points used, all cameras together |
| 49 | `head_left_out` | u8 | points left out as far off the fit |
| 50 | zero | u16 | |
| 52 | `head_mm` | 3 x f32 | x, y, z; NaN when not measured |
| 64 | `head_mm_error` | 3 x f32 | one standard deviation |
| 76 | `head_deg` | 3 x f32 | turn, nod, tilt |
| 88 | `head_deg_error` | 3 x f32 | one standard deviation |

`struct Head` with these fields, `RecordView::head`, `Record.head`. The table gains a last key
`"head":{"shape":"<name>@<version>","calibration":"<id>"}`, both `""` when there is none (then every head is not measured, why 5 or 6).

- [ ] **Tests first:** the contract's field table is still read and proved by `test_message.py`; `test_the_largest_message_fits`
  (every limit at once, two records and the table, each at most 8192 bytes); refused: a measured head with a NaN, an error that is
  not above 0, `head_cameras` naming a slot not measured, a state and why that disagree, a zero byte that is not 0; a slot not due or
  blocked carries NaN, NaN, 0; a version 1 message is refused by its version.
- [ ] **Every fixture and pose test for five cameras.** `test_nothing_says_four` searches `include src wl_xspectator` for a literal
  slot count outside `message.hpp` and `message.py`.
- [ ] **Asks:** both name version 2 and its new fields, and withdraw version 1.
- [ ] **Commit:** `Give the signals message five cameras and the head`

### Task 2: The rig file and the simulated rig (§2; closes XA-010)

**Files:** `rig/example.toml`, `cameras/`, `wl_xspectator/{rig,simrig,frames}.py`, `docs/contracts/{frame-record,signals}.md`,
`wl_xspectator/signalsref.py`, `src/signals.cpp`, their tests.

**Produces:** `ROLES` gains `face_front`; `[[camera]]` gains `every` (whole, 1 or more: it is triggered on each `every`-th set, set 0
included); `[session]` gains `stereoscope = true | false` and `[[camera]]` `blocked_by_stereoscope`. `Rig.status_due(slot, set) -> Status`
gives `not_due`, `blocked` or `measured`.

- [ ] `test_a_camera_not_due_keeps_its_signals`: with `every = 2`, a hand signal has the same states as at full rate, half as often
  renewed; its `changes`, holds in ms and `skipped` do not count the sets between.
- [ ] A frame that is due and missing is still `no_frame` in every second set, and still turns its signals not measured.
- [ ] `test_blocked_is_said_as_blocked`: with the stereoscope in, all three face slots are `blocked`, their signals not measured with
  why 10, and body and sound signals unchanged. The rule reads the lowest reason, as before.
- [ ] A camera file for each kind of picture (square 1520 x 1520; 1224 x 1024), all marked as examples.
- [ ] **Commit:** `Tell a camera not due and a blocked one from a lost one`

### Task 3: The page message and the page program for five cameras (§7)

**Files:** `docs/contracts/{page-message,page-server}.md`, `wl_xspectator/pagemsg.py`, `src/page_message.cpp` and its header,
`wl_xspectator/page/`, `src/lines.cpp`, `wl_xspectator/linesref.py`, `tests/golden/page-v2/` in place of `page-v1/`.

**Produces:** `v` 2; five cameras; a step's `head`: `null`, or `{"state":0,"why":0,"deg":[turn,nod,tilt],"deg_error":[...],
"provisional":false,"side":null}` with `side` `"left"`, `"right"` or `null` for a head turned away; the step keeps the last measured head
of its sets, and is not measured, with the lowest why, only if none was. From Task 5's open points of the behavior page: a
restless source that is out is listed with its why, and `/table` says how far back pictures are kept.

- [ ] Round trips, golden files, C++ against Python, as version 1's tests.
- [ ] The click-through page still passes all its tests with five cameras in the message; it shows the four it has a place for until Task 10.
- [ ] **Commit:** `Give the page message five cameras and the head`

### Task 4: One calibration for all cameras, and 3D points from it (§4, step 2)

**Files:** create `docs/contracts/calibration.md`, `wl_xspectator/calibration.py`, `include/xspectator/calibration.hpp`,
`src/calibration.cpp`, `src/calibration_file.cpp`, `tests/test_calibration.py`, `tests/cpp/calibration_test.cpp`,
`tests/fixtures/calibration/example.json`.

**Produces:** the file (JSON): `version` 1, `id` (the SHA-256 of its canonical text, 16 hex digits), `made` (date), per slot `role`,
`serial`, `width_px`, `height_px`, `fx fy cx cy`, `k1 k2 p1 p2 k3`, `R` (3 x 3) and `t` (mm) with `x_camera = R x_rig + t`, `rms_px`; `screen`: its
four corners in mm, top left first, as the animal sees it.
C++ `Calibration::load(path, rig)`; `bool project(slot, Vec3, Vec2&)`; `bool ray(slot, Vec2, Vec3& from, Vec3& to)`;
`bool triangulate(span<const Seen>, Vec3&, Vec3& error)` with `Seen{slot, x, y, sigma_px}`; the same names in Python.
`bool meet_screen(Vec3 from, Vec3 to, Vec2& mm)`: where a line meets the screen, from its center, x to the animal's right, y up.

- [ ] `test_a_point_to_the_animals_left_is_seen_there`: with a front camera on the z axis, a point at x = +50 mm is right of the
  picture's middle, one at y = +50 mm above it; `det R` is +1 or the file is refused.
- [ ] A point projected into any two cameras and back is found within 0.001 mm; with 1 px of noise the claimed error holds (95 of 100
  within twice it, seeded).
- [ ] `test_a_calibration_of_another_rig_is_refused`: another serial, role or picture size, by name.
- [ ] A point behind a camera, or two nearly parallel lines, gives false and never a number.
- [ ] The pairs' 3D points in the message come from it; without a calibration they stay NaN.
- [ ] **Commit:** `Put all cameras in one frame of the rig`

### Task 5: The simulated head, and the head shape (§4, step 3)

**Files:** create `wl_xspectator/simhead.py`, `wl_xspectator/headshape.py`, `include/xspectator/head_shape.hpp`,
`src/head_shape_file.cpp`, `docs/contracts/head-shape.md`, tests, `tests/fixtures/head/{shape,marks}.json`. The truth file goes to
version 2: the head's true place and angles after each set's keypoints, and five slots.

**Produces:** the shape file (JSON): `version`, `name`, `made_from` (`"scan"` or `"video"`), `provisional` (true exactly for video),
`accepted_by_person` (bool), `points`: name, `mm` (3), `error_mm`; at least 4 points, not in one plane within 2 mm. Origin
between the eyes; axes as the rig's when all angles are 0. `Shape::load` refuses one not accepted.
`simhead.draw(script, rig, calibration, shape, seconds, seed)`: a head that stays, turns, nods, leans, sinks and leaves, as keypoints
in every face camera; a point is hidden when it faces away from the camera, lies outside its picture, or is scripted hidden.
`headshape.from_marks(marks)`: from marked points and the two orbits' lower edges and ear canals (§4's zero).
`headshape.from_video(sets, calibration)`: the shape that best explains many sets seen by two or more cameras.

- [ ] `from_marks` on a scan turned and moved at will gives the same shape; swapped left and right marks are refused.
- [ ] `from_video` finds the simulated shape within 1 mm (root mean square) from 300 noisy sets; from sets that show one pose
  only, it refuses and says what is missing.
- [ ] Mouth and chin points in a shape are refused by name (`mouth_*`, `chin`, `tongue`, `lid_*`).
- [ ] The simulated keypoints agree with `Calibration::project` of the true head to 0.01 px without noise.
- [ ] **Commit:** `Describe an animal's head, and simulate one that moves`

### Task 6: The fit (§4, steps 4 and 5)

**Files:** create `include/xspectator/head_fit.hpp`, `src/head_fit.cpp`, `wl_xspectator/headref.py`, tests; `xspectator_replay --head`.

**Produces:** `HeadFit(const Calibration&, const Shape&, const HeadSettings&, const message::Table&)` and
`void fit(std::uint64_t set, std::span<const Keypoint>, std::span<const std::uint8_t, kSlots> status, message::Head& out) noexcept`.
Settings: `likelihood_floor`, `point_px` (how well the model places a point), `points_least`, `far_off` (in errors), `rounds_most`.
**Method:** least squares over the six numbers, in pixels, weighted by `point_px` and the shape's `error_mm`, with far-off points left
out. It starts from the last set's head and from fixed starting directions that cover the turns; the best end wins. The errors
come from the fit's own matrix, times the misfit where that is above 1.
**The reference** solves the same least squares its own way, to convergence, with numpy.

- [ ] `test_each_angle_has_the_sign_the_design_says`: one test a sign, from drawn points alone.
- [ ] Without noise: within 0.01 mm and 0.01°, from any start, over turns of ±120°, nods of ±40°, tilts of ±30°, wherever `points_least`
  points are seen.
- [ ] With noise: C++ and reference agree within a tenth of the claimed error, set by set.
- [ ] `test_two_poses_that_fit_alike_are_not_measured`: four nearly flat points in one camera. Not measured, why 7.
- [ ] One point swapped left for right is left out and counted; with half of them swapped, not measured.
- [ ] Too few points: why 7. All face cameras lost: 1; blocked: 10; no calibration: 5; no shape: 6. Never a stale head.
- [ ] No allocation in `fit` (the counting `operator new`); never more than `rounds_most` rounds from each start.
- [ ] **Commit:** `Find where the head is and where it points, with its error`

### Task 7: The head's signals, and looking away (§5)

**Files:** `docs/contracts/{signals,states}.md`, `src/signals_file.cpp`, `src/signals.cpp`, `wl_xspectator/signalsref.py`,
`src/states*.cpp`, `wl_xspectator/statesref.py`, their headers, fixtures and tests.

**Produces:** `Signals::step(set, keypoints, status, head, features, out)`, `head` a `const message::Head&`. New kinds, each with `error_most`
in degrees or mm, and the `on_after_ms` and `off_after_ms` that all have:

| Kind | Settings |
|---|---|
| `facing` | `area`: a polygon on the screen, mm from its center |
| `head_still` | `within_mm`, `within_deg`, `for_ms` |
| `head_in` | `box`: two corners, mm |
| `head_turning` | `faster_deg_s`, `window_ms`, `way`: `any`, `toward`, `away` (from the screen's center) |
| `turned` | `side`: `left`, `right`; `from_deg`: the turn after which a lost face counts as turned; `last_ms`: how old the last direction may be |

- [ ] Each kind on, off and not measured on scripted heads, at the edges of its numbers. An error above `error_most` is why 11.
- [ ] `facing` uses the error too: a line that meets the area, with an error that could put it outside, is still "on"; the error only
  decides whether it is measured. The contract says so in words.
- [ ] `turned`: a face lost after a turn to the left, with the left side camera still seeing part of the head, is "turned left". When the
  last direction and the cameras disagree, or the last direction is older than `last_ms`, both sides are not measured.
- [ ] `head_still` and `head_turning` never judge over a gap longer than their window.
- [ ] States: looking away holds when facing has been off the whole screen, or turned, for `looking_away.hold_s`; it is not measured
  when neither is known.
- [ ] **Commit:** `Give a task the head: facing, still, in place, turning, turned away`

### Task 8: Making a calibration from pictures of a board (§4, step 2)

**Files:** create `wl_xspectator/calibrate.py`, `tools/calibrate.py`, `tests/test_calibrate.py`; `docs/dependencies.md`, `wl.yaml`,
`pyproject.toml` (an extra, `calibrate`).

**Produces:** `tools/calibrate.py <pictures> <board.toml> <rig.toml> --out <file>`: finds a printed board's corners (OpenCV), solves lenses and
places of all cameras at once, puts the frame where the design says (from the board held at marked places and the screen's
corners), and writes the file with `rms_px` a camera. `tools/calibrate.py --check <pictures> <file>`: how far off the file is now.

- [ ] On drawn boards of known places: lens numbers and places come back within their stated errors; a camera turned by 0.5° since
  is found by `--check`.
- [ ] Too few pictures, a camera that shares no board with another, or boards all at one angle: refused, saying which camera and why.
- [ ] OpenCV's license is read from its own files, with the date. Without the extra, the tests skip, and fail in CI.
- [ ] **Commit:** `Calibrate all cameras from one printed board`

### Task 9: A whole simulated session, and the record of its errors (§9)

**Files:** `tests/test_head_session.py`, `tools/measure_head.py`, `docs/measurements/simulation/2026-12-24-head.md` (dated when made).

- [ ] `test_the_claimed_errors_hold`: a simulated session over the whole space, the design's five cameras, noise as set. Between 90 and 99
  of 100 heads lie within twice their claimed error, for each angle and direction, and for each camera set alone.
- [ ] Calibration (Task 8, from drawn boards), shape (`from_video`) and fit together, none given the truth.
- [ ] The record replaces nothing in the design; it stands beside §4's table and says **simulation** in its title and its first line.
- [ ] Each test runs in seconds; the long sweep is `tools/measure_head.py`'s, on two workers.
- [ ] **Commit:** `Hold the head's claimed errors against the truth, in simulation`

### Task 10: The page's head row (§7)

- [x] **The sketch:** approved 2026-12-26, `docs/mockups/sketches/2026-12-26-page-body-and-head.png` and `2026-12-26-head-panel.png`. They are the look to build. Heart rate and breathing wait for
  the plan of beats and breaths, which brings their messages; everything here is made so that they are only more rows of the same kind.
- [x] **The head panel** stands in the side column in place of the eyes when the head is free (the message has a head; with a posted head the eyes stay): the drawn head as the front camera sees it, turn, nod and tilt in words
  ("14° left ± 2°", the total error), still or moving, "provisional" for a shape from video. Four situations as in the sketch: measured, turned left or right, unsure (the error is larger than the signal file's limit), not measured with its reason and the side last seen.
  **Open:** "still or moving" says "not known" until the page is told which signal judges it (XA-032).
- [x] **Three rows** (turn, nod, tilt), 30 px high, under the signals: the value as a line, a gray band of twice the total error, zero dashed, a gap of more than 2 s dashed amber. Two lines of name: what it is, and its range.
- [x] **The fifth picture:** face front, square, between the two side pictures.
- [x] **Zoom (the PI):** a click on a row's name zooms its up-and-down axis, for every row, signals too: the row grows to 120 px and its range shrinks to what the last minute holds, band included, with the range's ends written at the axis. A second click, or Escape, puts it back. One row at a time.
  A click in the chart itself still shows the pictures of that moment. The name is a button: it can be reached and pressed by keyboard and says whether it is open. While zoomed the range only changes in steps, so that the line does not jump about.
- [x] **Hide (the PI):** a checkbox at each row's name. A hidden row leaves the chart and the page says "3 rows hidden" with "Show all" beside it. **Hiding changes only this page's drawing:** states, gaps in words, shares and recording go on, and a hidden row that is not measured is still named in amber. The choice is kept in the
  browser for the next visit, by the row's name; when the browser keeps nothing, all rows are shown. The state row cannot be hidden.
- [x] Tests in the browser at both sizes: overlap, clipping and color as before; each situation of the head panel; zoom by mouse and by key, on a signal and on a head row, with a gap and with no data; all rows hidden; a hidden row's gap still named; the choice after a reload; a click in the chart after hiding and
  zooming names the right moment; the drawn head turned left points right in the picture.
- [x] Then `docs/mockups/behavior.*` and `tools/make_page_session.py`.
- [x] **Commit:** `Show the head on the behavior page`

### Task 11: The summary for training (§6), when the files exist

After a session, per animal: the share of time in the box, how long the head was held still at a stretch, how often it turned away, and the
share not measured, beside the last sessions. It reads the session's files, so it waits for the build plan's Task 9.

## What waits for hardware or others
- Whether the camera can join pixels two by two; the graphics card's time with five cameras: before the camera is ordered.
- The bench test with a model head; everything with an animal (§3, §9).
- **wl-xcon:** the declared kind of session (no second confirmation: the PI, 2026-12-25), whether the stereoscope is in, and its reader of version 2.
  **wl-xgaze:** the eye box's fifth outputs, the dark eye lamp. **wl-xeval:** front pictures marked, and the scan marking tool.
