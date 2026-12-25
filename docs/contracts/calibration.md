# The calibration file (version 1)

One file puts all five behavior cameras in one frame of the rig, with the screen in it (the head tracking design's §4, step
2). The pairs' 3D points in the signals message come from it, and the head's place and direction will. It replaces
calibration by pairs. It is made at setup, checked each session, and made again when the check fails.

- **Its readings:** Python `wl_xspectator/calibration.py`, the reference, and C++ `include/xspectator/calibration.hpp`.
  `tests/test_calibration.py` runs both over the same files and points and requires the same answers.
- **Made by `tools/calibrate.py`** from pictures of a printed board: `../calibrating.md`, which also says how a person puts the
  frame in the rig, and what is refused so that it is never mirrored or turned. Beside the file it writes `<file>.made.json`: the errors
  of each camera's numbers, and the board's file. No reader of the calibration needs that record; the tool's `--check` does.
- **`tests/fixtures/calibration/example.json` is a fixture, not a rig,** written by `tools/make_calibration_fixture.py`: five
  simulated cameras. **Every number in it is ASSUMED**, and the tool says where each comes from.

## The frame

Right-handed, mm, fixed to the rig: origin at the usual place between the eyes, **x to the animal's left, y up, z from the
animal to the screen**. A camera's own frame is x right in its picture, y down in its picture, z ahead of it, away from the
camera, also right-handed. So a camera that looks back at the animal has the animal's left on the right of its picture.

`face_left` and `body_left` stand on the animal's left (x above 0).

## The file

JSON in UTF-8, one object. Every key is required, and one not listed here is refused by name.

| Key | Holds |
|---|---|
| `version` | 1 |
| `id` | the calibration's id: 16 lowercase hex digits (below) |
| `made` | the day it was made, `YYYY-MM-DD` |
| `cameras` | a list of five, slot k at place k (below) |
| `screen` | the screen's four corners, `[x, y, z]` in mm: top left, top right, bottom right, bottom left, as the animal sees it |
| `place_error_mm` | three numbers above 0: how far off in place this calibration alone puts a head at the usual place, along x, y and z, one standard deviation, mm |
| `direction_error_deg` | three numbers above 0: and how far off in direction, about x, y and z, degrees |

Each camera:

| Key | Holds |
|---|---|
| `slot` | its place in the list, 0 to 4 |
| `role` | `face_left`, `face_right`, `body_left`, `body_right` or `face_front`, each once |
| `serial` | the camera's serial number, at most 64 bytes with no control character; `""` in simulation |
| `width_px`, `height_px` | its picture's size, whole numbers from 1 to 65535 |
| `fx`, `fy` | the focal length, px, above 0 |
| `cx`, `cy` | where its axis meets the picture, px |
| `k1`, `k2`, `p1`, `p2`, `k3` | the lens errors, in this order: `k` radial, `p` tangential |
| `R` | the rotation, three rows of three numbers |
| `t` | the shift, three numbers, mm: **`x_camera = R x_rig + t`** |
| `rms_px` | what was left over when it was made: the root mean square distance, px, 0 or above |

**The frame's own errors** (`place_error_mm`, `direction_error_deg`) are one fixed offset, the same in every set until the next
calibration. The head's total error holds them (`head-fit.md`).
- **They come from the marks' uncertainty,** `held_mm` and `held_deg` of the board's file, and what the pictures leave open, through
  the calibration's least squares: what the errors of all face cameras' numbers together make of a head, taken as the corners of a cube of
  60 mm around the usual place, which every face camera sees. Four marks held to 1 mm and half a degree give about 0.5 mm and
  0.25 degrees (COMPUTED), nearly all of it from the marks.
- **They assume** that `square_mm` is right, that the marks were held as well as the board's file says, each its own way, and that no
  camera was moved since. They are for a head near the usual place; `head-fit.md` adds what the direction's error does farther away.

**From a point to a pixel.** With `(X, Y, Z) = R x_rig + t`, `x = X / Z`, `y = Y / Z` and `s = x^2 + y^2`:

    d = 1 + k1 s + k2 s^2 + k3 s^3
    pixel x = fx (x d + 2 p1 x y + p2 (s + 2 x^2)) + cx
    pixel y = fy (y d + p1 (s + 2 y^2) + 2 p2 x y) + cy

Pixels are full-sensor, x right, y down, **a pixel's center at an integer**, as in the signals message.

**A file is refused,** with the key that is wrong, when a rule above is broken, and when:
- `R` is mirrored (its determinant is below 0), or `R R^T` is off the unit matrix by more than 1e-6 anywhere;
- the screen's corners are more than 5 mm off a flat rectangle, or do not run as the animal sees them: top left first, then
  to its right. A mirrored or turned list is refused, never put right;
- `id` is not the id of what the file holds.

**It is refused as another rig's** when a slot's `role`, `serial`, `width_px` or `height_px` is not the rig's. A `serial` of `""`
in both is right (simulation); `""` in only one of them is refused.

## The id

The first 16 digits of the SHA-256, in lowercase hex, of this text in UTF-8, each line ending in a newline (U+000A). A key and
its values are one space apart. `<number>` is the value's IEEE 754 double as 16 lowercase hex digits, highest byte first, and a
-0 is written as 0. So the id is the same however a number is written in the file (`400`, `400.0`, `4e2`).

    calibration 1
    made <made>
    camera <slot>                          (this line to rms_px: once a camera, slots 0 to 4)
    role <role>
    serial <serial>                        (with "", the line ends in the space)
    width_px <decimal digits>
    height_px <decimal digits>
    fx <number>                            (then fy, cx, cy, k1, k2, p1, p2, k3: a line each, in this order)
    R <number> ... <number>                (nine, row after row)
    t <number> <number> <number>
    rms_px <number>
    screen <number> ... <number>           (twelve, corner after corner)
    place_error_mm <number> <number> <number>
    direction_error_deg <number> <number> <number>

The signals message's table names the id (`head.calibration`), so every record says which calibration its 3D numbers rest on.

## What is worked out from it

Each function gives an answer or says that there is none (C++ `false`, Python `None`), never a rough number. In C++ none of
them allocates, waits, opens a file or runs an unbounded loop.

- **`project(slot, point)`**: the pixel a point is seen at, also outside the picture. None for a point beside or behind the camera,
  or so far to the side that the lens model turns back on itself: two lines would share a pixel there.
- **`ray(slot, pixel)`**: the line seen at a pixel, from the camera's center to the point 1 mm along it. The lens errors are undone
  in at most 20 rounds; none where that is not settled to 1e-6 px.
- **`triangulate(seen)`**: the point that fits all the lines best, from two or more different cameras, each with where it saw the
  point and that place's `sigma_px`. It is the point whose pixels are nearest to those seen, by least squares, each distance
  divided by its `sigma_px`. `error` is one standard deviation along x, y and z, from the fit's own matrix, **times the misfit
  where that is above 1**: `sqrt(sum of squares / (2 n - 3))` for n cameras. None for fewer than two cameras or a camera named twice, for
  lines that are all within 2 degrees of parallel, and for a point behind one of the cameras.
- **`meet_screen(from, to)`**: where the line from `from` through `to` meets the screen's plane ahead of it, in mm from the
  screen's center: **x to the animal's right, y up**. Also given outside the screen. None for a line along the screen or away from it.

## The pairs' 3D points

`PairPoints` fills each pair's points in a record (`signals-message.md`), in mm in the frame above.
- With no calibration every point is NaN.
- With one, the message's table must name its id, and each of the pair's points must be a keypoint of both its cameras. The signal file must
  have `pairs.floor` and `pairs.far_off` (`signals.md`) when a pair has points. Each is refused by name.
- A point is given when both cameras were measured (status 0), both saw it with a likelihood at or above `pairs.floor`, and
  `triangulate` gives an answer whose misfit (above) is at most `pairs.far_off`. Otherwise it is NaN. The message holds no
  error for these points.
- **`pairs.far_off` counts in errors of 1 px each**: the model gives a keypoint no error of its own. A point swapped or misplaced
  in one picture makes the two lines miss each other, and beyond the setting it is not given.
- **What it cannot see: a wrong place along the same line.** Each camera's line to the point lies in a plane with the other camera.
  A point misplaced within that plane still gives two lines that meet, at a wrong place, and it is given. The two side face
  cameras stand at eye height, one on each side. So **with a level head, left and right eye swapped in one of them is not seen**, and
  the point given lies between the eyes, before or behind them. With a tilted head it is seen.
