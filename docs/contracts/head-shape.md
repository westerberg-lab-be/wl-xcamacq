# The head shape file

One animal's head in 3D: the points of its face and head that hold still on the skull, in mm, each with its error (the head
tracking design's §4, step 3). The head's place and angles are found by laying this shape on what the cameras see.

- **Its readings:** Python `wl_xspectator/headshape.py`, the reference, which also makes the files, and C++
  `include/xspectator/head_shape.hpp`. `tests/test_head_shape.py` runs both over the same files.
- **`tests/fixtures/head/` is an invented head,** written by `tools/make_head_fixture.py`. No animal's shape is in this
  repository, and none may be: it is public.

## The frame

The head's own, and the rig's (`calibration.md`) when all three angles are 0: **x to the animal's left, y up, z out of the face
toward the screen**, mm, right-handed. **The origin is midway between the eyes.** The left eye is the middle of every point named
`eye_..._l` (`eye_l`, or its corners `eye_in_l` and `eye_out_l`), the right eye that of `eye_..._r`.

A point `p` of the shape is in the rig at `R p + t`, with `R = Ry(turn) Rx(-nod) Rz(tilt)`, the angles in degrees: turn positive
to the animal's left, nod positive up, tilt positive toward its right shoulder.

**What "level" is depends on how the shape was made,** below. So the angles of a scan's shape and a video's differ by a fixed
amount.

## The file

JSON in UTF-8, one object. Every key is required, and one not listed here is refused by name.

| Key | Holds |
|---|---|
| `version` | the shape's own version, a whole number from 1 to 999999. A new shape of the same animal has a new one |
| `name` | the shape's name; `<name>@<version>` is the signals message's `head.shape`, at most 64 bytes, with no control character |
| `made_from` | `"scan"` or `"video"` |
| `provisional` | true for a shape from video, false for one from a scan |
| `accepted_by_person` | whether a person has looked at it and accepted it |
| `points` | a list of 4 to 36 (below) |

Each point:

| Key | Holds |
|---|---|
| `name` | the keypoint's name, 1 to 16 bytes, as the cameras' tables have it; each once |
| `mm` | `[x, y, z]` in the frame above |
| `error_mm` | its error, one standard deviation along any axis, above 0 |

**A file is refused,** with the key that is wrong, when a rule above is broken, and when:
- **a point moves against the skull:** its name, up to the first `_`, is `mouth`, `chin`, `tongue` or `lid`;
- **the points are flat:** some plane through three of them has all of them within 2 mm, or all lie on one line. Such points fit two poses alike;
- **no person has accepted it** (`accepted_by_person`). `Shape::load` and `Shape.load` refuse it; Python's `Shape.read` reads it, to look at.

**Accepting is a step of its own:** a shape is made with `accepted_by_person` false, and only `headshape.accept(path)`, which a person
calls after looking at the shape, sets it. Nothing in this repository calls it but its test.

`version` is the shape's, not this format's. A change of the format adds or removes a key, and an old reader refuses that by name.

## From a scan

`from_marks(marks)`. The marks are points a person marked on the scan's skin surface: a JSON file with `version` and `name` (the
shape's), `points` (as above, `error_mm` being how well each was marked) and `zero`, which holds four places: `orbit_l` and
`orbit_r`, the lower edges of the orbits, and `ear_canal_l` and `ear_canal_r`. All are in mm in the scan's own frame, **which may lie in
any place and direction**.

- **The zero is the skull's (the PI):** all angles are 0 when the plane of those four is level and points at the screen. x runs along the sum of
  the two lines from right to left, y at a right angle to the plane, z ahead from the ear canals to the orbits.
- **Refused:** a mirrored scan, left and right swapped in all or some of the marks, and orbits given for ear canals. Left, right and front
  come from the names, so up follows from them; the eyes must then lie above the orbits' lower edges, by more than twice their error,
  and every `..._l` point to the left of its `..._r`.
- **What the marks alone cannot show:** a mirrored scan whose left and right were also named as they look. That is a head that could
  be, and it is taken. Whoever accepts the shape looks for it, by something known to be on one side.
- `error_mm` is the mark's own. How well the four places of the zero were marked is not in it: 1 mm at one ear canal nods the
  whole frame by about half a degree on a head of the invented one's size (COMPUTED).

## From video

`from_video(sets, calibration, name=, version=)`, until there is a scan. Each set is what the cameras saw at one trigger: slot, name, pixel and the
pixel's error (`Spot`). It finds the shape and the head's place in every set together, by least squares of the pixels' distances. **The
size comes from the calibration**, not from the points.

- **It is always `provisional`.**
- **Its zero is not the skull's.** The orbits and ear canals are not among the points, so the frame rests on what is: x along the sum of the
  lines from every `..._r` point to its `..._l`, and **level is the line from the middle of the ears (`ear_..._l`, `ear_..._r`) to the middle of the
  eyes**. The ears' points are on the skin, above or below the ear canals. So nod is off from a scan's by a fixed amount, not
  known until a scan is made: 6.7 degrees on the invented head. Turn and tilt differ by as much as the face is uneven. When a scan's
  shape replaces it, everything set in nod (an area on the screen) is set again.
- **`error_mm` comes from the fit:** chance alone. A model that places a point wrong in the same way in every picture makes a wrong
  shape with a small error.
- **Give it only points the model saw well.** Every one given counts; none is left out as far off.
- **Refused, saying what is missing:** fewer than ten sets in which two cameras see a point at once, for every point given; and a head
  that hardly turns: one set in ten must be turned by 10 degrees or more from the sets' middle direction. Sets of one pose show
  each point from one side only. Also refused: no `eye` or `ear` on a side, and left and right swapped, which would hang the head upside
  down in the rig.
- The numbers ten, one in ten and 10 degrees are this program's choices, ASSUMED until there are real videos.
