# One frame's record, `XSFR` (contract, version 1)

One behavior camera's image and what is known about it, on disk. It is wl-xeyes' raw video record of format version 2
(its `docs/contracts/raw-video.md`) byte for byte, but for three things: the magic is `XSFR`, the version is 1, and byte
6, the eye there, is the camera's **slot** here. wl-xspectator keeps its own record because wl-xeyes' `pack` refuses a
record of no eye (the plan's Call 5).

- **Its readings:** Python `wl_xspectator/frames.py` (`pack`, `unpack`, `write`, `read`), and in C++ `pack_frame` and
  `unpack_frame` in `include/xspectator/frame.hpp`, which come with the plan's Task 3b (they need wl-xeyes' `xcore`, whose
  `pack` they call: preflight F20). Both are held to the golden files in `tests/golden/frame-v1/`, which
  `tools/make_golden_frames.py` writes and `--check` compares.
- **Who writes it:** the simulated rig (`wl_xspectator/simrig.py`) and `tools/make_footage.py`, for the program's
  footage player to play.
- **The table below is read by `tests/test_frames.py`**, which checks that each field sits at its offset and that
  changing it changes only its own bytes.

## The record

72 bytes, then the pixels, row by row from the top left, as `pixel_format` lays them out (wl-xeyes' "Pixels").
Little-endian, no padding.

| Offset | Type | Field | Meaning |
|---|---|---|---|
| 0 | 4 bytes | `magic` | `XSFR` |
| 4 | u16 | `version` | 1 |
| 6 | u8 | `slot` | the camera's slot in the rig file, 0 to 4 |
| 7 | u8 | `barcode` | the barcode line as the camera read it on this image: 0 low, 1 high, 2 unknown |
| 8 | u64 | `frame` | the camera's frame number, counted over the triggers it is given |
| 16 | u64 | `pulse` | the trigger's number as the source counted it (a simulation's or footage's own count; a camera's is its frame number) |
| 24 | i64 | `camera_ns` | the camera's time at the start of the exposure, ns, on its own clock |
| 32 | u32 | `exposure_ns` | exposure, ns |
| 36 | u16 | `width` | px |
| 38 | u16 | `height` | px |
| 40 | i64 | `arrived_ns` | this PC's monotonic time when the image arrived, ns; 0 not known |
| 48 | u8 | `bits` | of each pixel: 8, 10, 12 or 16 |
| 49 | u8 | `pixel_format` | 0 `mono8`, 1 `mono10p`, 2 `mono12p`, 3 `mono16` |
| 50 | u16 | `lines` | each input line's state as the image was exposed, line k in bit k: 1 high |
| 52 | u16 | `lines_read` | which lines the camera read: a 0 in `lines` means low only where this has a 1. 0: none read |
| 54 | u16 | `reserved_54` | 0 when written, not looked at when read |
| 56 | u64 | `triggers` | the camera's own count of the triggers it took; 2^64 − 1 not known |
| 64 | i32 | `gain_mdb` | the gain as the camera applied it to this image, in thousandths of a dB; −2^31 not known |
| 68 | u32 | `reserved_68` | 0 when written, not looked at when read |

**Refused,** when written and when read: another magic or version; a `slot` above 4; a `barcode` above 2; a width or
height of 0; a `pixel_format` above 3, or `bits` it does not hold (`mono8` 8, `mono10p` 10, `mono12p` 12, `mono16` 10,
12 or 16); and pixels that are not as many bytes as the format says. Every other number is taken as it is.

**A camera with `every` above 1** (the rig file) is triggered on each `every`-th set only, set 0 included, and numbers
its frames and its `triggers` by its own triggers. So a frame number left out is an image that was lost at every rate: a
set the camera was **not due** in leaves none out, and has no record. In a simulation `pulse` still counts the rig's
triggers. **A blocked camera's** images are recorded as any other's; the record does not say "blocked".

**The camera's clock is not the PC's.** Only differences between two `camera_ns` of one camera mean anything. How `triggers` places a frame in its set is the gathering's (the plan's
Task 3b, `Gather`; preflight F19), not this record's.

## A file

Records one after another, with nothing before, between or after them: **one camera's images**, in the order they
came, all of **one slot, one size and one pixel format**. The writer refuses a record that differs from the first in
any of the three, and so does the reader. A file has no header and no count, so a program that is killed leaves a file
that is whole up to its last record.

- **A cut file** gives every whole record, then says "cut short" (Python's `read` raises `CutShort`).
- **A damaged record** ends the reading, for nothing says where the next one starts.

## The simulation's barcode (a simulation, not the lab's code)

The simulated rig and the simulated cameras of the plan's Task 3b (`LinedCamera`) draw the barcode line's state per
trigger the same way, so that Python and C++ agree on every bit: the state at trigger `t` (counted from 0) is the
lowest bit of the `t`-th number (counted from 0) of splitmix64 started at the seed:

    z = seed + (t + 1) × 0x9E3779B97F4A7C15             (mod 2^64)
    z = (z XOR (z >> 30)) × 0xBF58476D1CE4E5B9          (mod 2^64)
    z = (z XOR (z >> 27)) × 0x94D049BB133111EB          (mod 2^64)
    z = z XOR (z >> 31);    state = z AND 1

It is the same splitmix64 as `TruthPose`'s (`src/pose_truth.cpp`). The lab's barcode is the sync box's, and nothing here
decodes it.

## The golden files (`tests/golden/frame-v1/`)

| File | What |
|---|---|
| `three_frames.bin` | three records of 192 × 120 `mono8`, slot 2: the barcode low, high and unknown; lines read and not; `triggers` and `gain_mdb` known and not |
| `three_frames.json` | the same records' fields by name, and the rule that made each pixel |
| `slot_five.bin` | one record whose slot is 5: refused by both readings |

## Changing it

Any change takes a new format version and new golden files in a new directory.
