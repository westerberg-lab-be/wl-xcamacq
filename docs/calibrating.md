# Calibrating the cameras

How a person makes the rig's calibration file (`contracts/calibration.md`) from pictures of a printed board, and checks it later.
The tool is `tools/calibrate.py`, offline; it needs OpenCV: `pip install -e ".[calibrate]"`. **Tried on drawn pictures only: no
board is printed and no camera is bought.** Every number in `board/example.toml` is ASSUMED.

**With no animal in the rig.** Cameras, lenses and screen fixed as in a session, the stereoscope out, focus and aperture locked.

## 1. The board
1. Copy `board/example.toml` for the rig. Its comments say what each number is.
2. `python tools/calibrate.py --draw <board.toml> --out board.png`, and print it, not scaled to fit. Glue it on something flat and
   stiff. It must be matte.
3. **Look at it through a camera under the infrared lamps first.** Some black inks are pale in infrared; the squares must be black.
4. **Measure the print, after it is glued.** With calipers, from the outer edge of the first square to the outer edge of the last, along
   a row of all `squares_x` squares and then along a column of all `squares_y`. Divide each by its number of squares. The two must agree
   to 0.5 %; if not, the printer stretched one direction: print again. Write their mean in `square_mm`, and measure `marker_mm` the
   same way on a few markers. Never write what the drawing should have been: "fit to page" is a few percent, and the usual mistake.
   **Every length in the file rests on this one, and the stated errors take it as right.** Calipers good to 0.1 mm over 180 mm give
   0.06 % (ARITHMETIC): 0.3 mm for a camera 600 mm away.

## 2. The marks: where the rig's frame comes from
The frame: the origin at the usual place between the eyes, **x to the animal's left, y up, z from the animal to the screen**. *Left* is
always the animal's, as it sits facing the screen.

1. Fix a holder so that the board's middle is at the usual place between the eyes: the board **upright** (its picture's top at the
   top, checked with a level), its **print facing the screen**, and as far from the screen at its left edge as at its right. This is
   the mark `[0, 0, 0]`.
2. Choose at least two more places, not in one line with it, that the holder reaches by a measured shift with the board still
   upright and facing the screen: for example 60 mm to the animal's left `[60, 0, 0]`, 40 mm up `[0, 40, 0]`, and 60 mm toward the
   screen `[0, 0, 60]`. Write each, and its picture's name, as a `[[mark]]`.
3. Write in `[marks]` how well the holder really repeats: `held_mm` and `held_deg`. The stated errors rest on them.
4. **The screen.** No camera sees its front, so a person measures it: for each corner of the lit picture, how far it is to the
   animal's left (x), above (y) and ahead (z) of the board's middle at `[0, 0, 0]`. Write them in the order the animal sees: top left, top
   right, bottom right, bottom left. Then measure the straight distance from the middle to each corner by tape, into
   `from_middle_mm`. The two are compared.

## 3. The pictures
A folder for each camera's slot, `0` to `4`, with one gray `.png` or `.pgm` for each moment the board is held still, **the same name in each
folder** (`mark_left.png` in all five). A camera that does not see the board then still has its picture.

1. One at each mark, by its name.
2. About ten near the head for the face cameras: turned 20 to 45 degrees to the left, to the right, up and down, and rolled, so that
   it reaches each picture's edges. **Turned to the animal's left, the left cameras and the front one see it together; to
   the right, the right ones and the front one.** That is what ties cameras that face each other.
3. About ten around the chest for the body cameras, the same way, out to their pictures' corners.

Hold it still: all cameras must see it in one place.

## 4. Make the file

    python tools/calibrate.py <pictures> <board.toml> <rig.toml> --out <file>.json

It prints each camera's place and lens, each with one standard deviation of its error, and `rms_px`, what was left over. Beside the file it
writes `<file>.made.json`: those errors, how many pictures and corners each camera had, and the board's file as it was. Keep the two
together; the check needs it. Neither is ever written over.

**Read the places before using it:** is each camera where it stands in the room?

**What it refuses,** naming the camera or the picture:
- too few pictures of the board, or too few that show more of it than one row and a corner; boards all at one angle, or in one part of a camera's picture; a camera that shares too few boards;
- a picture where the board moved between the cameras' pictures;
- **a mirrored or turned frame:** marks that do not stand as the file says (left and right, up and down, or ahead and back
  swapped, or a board held upside down), a left camera that comes out on the right, a front camera behind the animal, or a screen whose
  corners do not run as the animal sees them. It says where the board stood. It never puts such a thing right itself;
- **a print that is not the size `square_mm` says.** The marked places were measured on the rig in true mm, so they tell the size too,
  as well as the board was held: `held_mm` over how far the marks lie from their middle, all taken together (the root of the sum of the
  squares). In `board/example.toml` that is 1 mm over 81 mm, 1.2 %. It refuses beyond three times that, 3.7 %, and says what a square
  measures by the marks (ARITHMETIC; the three was set before any result);
- a screen whose two measurements differ.

**What it cannot see:**
- **a smaller error of `square_mm`.** With those marks one of 3 % mostly passes, one of 3.7 % every second time, and one of 6 % still in
  3 of 100. A 3 % error puts a camera 600 mm away 18 mm off, and no stated error says so. **So the calipers of step 1 are what
  counts.** Marks twice as far apart, or held twice as well, halve these numbers. The tool prints what a square measures by the marks:
  look at it, also when nothing was refused;
- a middle that is not at the usual place between the eyes.

## 5. Check it, each session

    python tools/calibrate.py --check <pictures> <file>.json

Six or more new pictures, of boards held anywhere two or more cameras see them, in the same five folders; fewer are refused. For each camera it says how
far off it is in pixels and, when it no longer fits (`[check] most_off_px`), which camera moved and by about how much. It changes nothing.
Exit 0: it fits. 1: it does not, or a camera shared no board and was not checked. 2: refused.

- It names a camera only when at least three others still fit each other. Else it says that it cannot tell.
- **How small a move it sees** (drawn corners, the fixture's cameras, `most_off_px` = 1.5; held by `tests/test_calibrate.py`): a camera shifted
  sideways across its view by 3 mm is found, each of the five. **A smaller sideways shift can be missed: the right body camera, 1 mm to the
  side, is said to fit.** For the face cameras it sees least when one swung on its arm about the head and still points at it: 0.5 degrees of that, 2 to 5 mm of the camera's place, is said to fit; 1 degree, 3.5 to 10.5 mm, is
  found. Look at the arms and their locks, too.
- **A picture does not say which camera took it.** The check goes by the folders and the pictures' sizes, not by serial numbers: after a
  camera was exchanged for another of its kind, calibrate again.
- **It does not show cameras that all moved together, or a moved screen.** When the frame the cameras stand on, the chair or the screen was
  moved, calibrate again.

## How it works
OpenCV finds the corners and solves each camera alone, to start from, by the pictures that show more than one row of the board and a
corner. Then all lenses, all places of cameras and all places of the board are solved at once by least squares
(`wl_xspectator/calibrate.py`), each camera's corners weighed by their own scatter, and a corner far off counting less (Huber's
weights). The marked boards are part of it with `held_mm` and `held_deg`, and the frame is first laid where all of them fit best: the
pictures say nothing of it.
The solve ends when a full step would gain next to nothing. The errors come from the fit's own matrix.
`k1`, `k2` and `k3` are held loosely near 0 (`usual_k`), since a narrow lens hardly shows its `k3`.
