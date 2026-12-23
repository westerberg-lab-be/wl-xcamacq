# The truth file (contract, version 1)

Where every keypoint of a simulated rig really was, set by set. With it, a whole simulated session is judged against
known truth. Owned by the plan's Task 4 (preflight F9).

- **Who writes it:** the simulated rig (`wl_xspectator/simrig.py`, the plan's Task 3), through `wl_xspectator/truth.py`.
- **Who reads it:**
  - `TruthPose` in C++ (`include/xspectator/pose.hpp`, `src/pose_truth.cpp`): the truth plus Gaussian noise, as pose;
  - the signals' tests in C++ and Python (the plan's Task 7), through `wl_xspectator/truth.py`.
- **Never in a session** on the rig. These are a simulation's numbers.

## Sets and triggers

- **Record s is set s:** the frames the program groups as its set s, counted from the program's first aligned trigger
  (the plan's Call 8).
- **`first_trigger`** is the simulation's trigger at which set 0 was taken. The simulation's trigger 0 is not set 0 when
  the program's first frames were dropped or a camera opened late. The writer knows its own script, so it starts the
  records there.
- A set past the last record has no truth: `TruthPose` fails it, and its keypoints are all NaN, NaN, 0.

## Layout, little-endian

| Offset | Bytes | What |
|---|---|---|
| 0 | 4 | `XSTR` |
| 4 | 2 | Version, 1 (u16) |
| 6 | 2 | Reserved, 0 (u16) |
| 8 | 4 | J, the header's length in bytes (u32) |
| 12 | J | The header: UTF-8 JSON, below |
| 12 + J | 12 per keypoint | The records: set after set; within a set, the slots in order; within a slot, its keypoints in order |

**The header** is one JSON object: `{"first_trigger": <u64>, "sets": <u64>, "slots": [{"role": ..., "keypoints":
[...]}, ...]}`.
- `slots` lists four entries, slot k at index k: the camera role and that camera's keypoint names, in the order the
  signals table sends them (table order).
- Roles differ.
- Names: 1 to 16 bytes, no two alike in a slot, at most 48 a slot.

**A keypoint** is 12 bytes:

| Offset | Bytes | What |
|---|---|---|
| 0 | 4 | x, full-sensor pixels, x right (f32) |
| 4 | 4 | y, full-sensor pixels, y down (f32) |
| 8 | 1 | 1 if visible in that camera, 0 if hidden (u8) |
| 9 | 3 | 0 |

The file is exactly `12 + J + sets x (keypoints of all slots) x 12` bytes long. A reader refuses any other length, a
visible byte other than 0 or 1, padding that is not 0, and a header that breaks a rule above, each by name.

## What `TruthPose` makes of it

`TruthPose(truth_path, noise_px, seed)` reads the header when it is made, so its slots are known before `start`; it
reads the records in `start`. For set s, each slot whose frame is present gets:
- `x + N(0, noise_px)` and `y + N(0, noise_px)`, from splitmix64 and Box-Muller, seeded with `seed`;
- likelihood 1 where the truth says visible, and 0.05 where not. A simulation's numbers.

An absent frame gives NaN, NaN, 0. Its facts are named `truth@1` and hold no network.

**Golden file:** `tests/golden/pose-v1/truth.bin`, three sets of the fixture's 13 keypoints, one hidden, with
`first_trigger` 7. Python writes it (`tools/make_fixture_net.py`), and C++ reads it (`tests/cpp/pose_test.cpp`).
