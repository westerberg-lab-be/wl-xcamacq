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

**One zero, however the shape was made:** all angles are 0 when the plane through the orbits' lower edges and the ear canals is level and points
at the screen. On a scan these four places are marked on the skull; in video, where they show on the skin (below).

## The file

JSON in UTF-8, one object. Every key is required, and one not listed here is refused by name.

| Key | Holds |
|---|---|
| `version` | the shape's own version, a whole number from 1 to 999999. A new shape of the same animal has a new one |
| `name` | the shape's name; `<name>@<version>` is the signals message's `head.shape`, at most 64 bytes, with no control character |
| `made_from` | `"scan"` or `"video"` |
| `provisional` | true for a shape from video, false for one from a scan |
| `accepted_by_person` | whether a person has looked at it and accepted it |
| `zero_error_deg` | how well the zero is known: one standard deviation of turn, nod and tilt, degrees, each above 0, from the errors of the marks it was made from |
| `zero_error_mm` | how well the origin is known, midway between the eyes: one standard deviation along any axis, mm, above 0 |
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
shape's), `points` (as above, `error_mm` being how well each was marked) and `zero`, which holds four places, each with `mm` and `error_mm`: `orbit_l` and
`orbit_r`, the lower edges of the orbits, and `ear_canal_l` and `ear_canal_r`. All are in mm in the scan's own frame, **which may lie in
any place and direction**.

- **The zero is the skull's (the PI).** x runs along the sum of
  the two lines from right to left, y at a right angle to the plane, z ahead from the ear canals to the orbits.
- **Refused:** a mirrored scan, left and right swapped in all or some of the marks, and orbits given for ear canals. Left, right and front
  come from the names, so up follows from them; the eyes must then lie above the orbits' lower edges, by more than twice their error,
  and every `..._l` point to the left of its `..._r`.
- **What the marks alone cannot show:** a mirrored scan whose left and right were also named as they look. That is a head that could
  be, and it is taken. Whoever accepts the shape looks for it, by something known to be on one side.
- `error_mm` is the mark's own. How well the zero is known is apart from it, in `zero_error_deg`: 1 mm at each of the four places
  gives 1.1, 1.0 and 1.1 degrees on the invented head (COMPUTED).
- `zero_error_mm` comes from the `error_mm` of the eyes' points, each point's error its own: four corners of 0.5 mm give 0.25 mm
  (ARITHMETIC). It says how well these points were placed, not whether "the middle of the corners" is the eye.

## From video

`from_video(sets, calibration, zero, name=, version=)`, until there is a scan. Each set is what the cameras saw at one trigger: slot, name,
pixel and the pixel's error (`Spot`). It finds the shape and the head's place in every set together, by least squares of the
pixels' distances. **The size comes from the calibration**, not from the points. It is always `provisional`.

**The zero is marked by a person** in some of the pictures of the same sets (`ZeroSpot`: the set, the slot, the place, the pixel and its error). The four places
are not keypoints of the model, and never enter the file's `points`. Since the head's place in each set is known from the fit, each is
located on the head from its marks, and the frame is then built exactly as from a scan. Without them there is no shape.

**What the person does:**
1. Choose sets in which the face cameras see the head well, with the head turned in clearly different directions: as far to each side
   as it goes, straight ahead, and nodded up and down.
2. **Each ear canal: mark its opening in 6 pictures** of the side camera that shows it, each with the head in another direction, the
   outermost at least 30 degrees apart. One picture, or several of one direction, cannot tell how deep it lies.
3. **The lower edge of each orbit: mark the lowest point of the bony rim, as it shows through the skin, in 6 pictures:** at 3 moments, in the front camera and
   the side camera of that side at once.
4. Left is always the animal's left. State for each mark how far off it may be, in px.
5. If a place is refused, mark it in more pictures, as the message says. When the shape is made, look at `zero_error_deg`, then accept it or not.

With this many marks of 2 px each, `zero_error_deg` is 0.1 to 0.2 degrees on the invented head, **in simulation**.

- **What `zero_error_deg` does not hold: skin is not bone.** The marks are where bone shows on the skin, and the skin lies over it. So the zero has
  a further, fixed amount against the skull's, the same in every picture, that no fit can know. A scan ends it. When a scan's shape replaces this
  one, what was set in angles or drawn on the screen is looked at again.
- **`error_mm` comes from the fit,** and `zero_error_mm` from it: chance alone. A model that places a point wrong in the same way in every picture makes a wrong
  shape with a small error.
- **Far-off spots are left out, and counted.** A first fit lets a spot pull no harder from 2 of its errors on; then every spot more than 5 of its errors from
  where the shape would be seen is left out, until the same ones stay out. `from_video` returns the shape, for each point how many of its spots were left
  out (`left_out`), and how many sets were used (`sets_used`). A point swapped in most pictures is not seen this way: it is then the shape.
- **Refused, saying what is missing:** fewer than ten sets in which two cameras see a point at once, for every point given, also after
  far-off spots are left out; and a head that hardly turns: one set in ten must be turned by 10 degrees or more from the sets' middle direction.
- **Refused, naming the place of the zero:** one that is not marked; one that its marks cannot locate to **2 mm** (`ZERO_WITHIN_MM`), one standard
  deviation along its worst direction; and one whose marks do not agree, a mark lying more than 5 errors from where all put it.
- **Refused as from a scan:** left and right swapped in the points or in the marks, and a mirrored head.
- The numbers ten, one in ten, 10 degrees, 2 and 5 errors and 2 mm are this program's choices, ASSUMED until there are real videos.
