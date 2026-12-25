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
4. Measure across all the squares with calipers, divide by their number, and write that in `square_mm`. The same for `marker_mm`.
   Every length in the file rests on this one, and the stated errors do not include it.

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
- too few pictures of the board, all at one angle, or in one part of a camera's picture; a camera that shares too few boards;
- a picture where the board moved between the cameras' pictures;
- **a mirrored or turned frame:** marks that do not stand as the file says (left and right, up and down, or ahead and back
  swapped, or a board held upside down), a left camera that comes out on the right, a front camera behind the animal, or a screen whose
  corners do not run as the animal sees them. It says where the board stood. It never puts such a thing right itself;
- a screen whose two measurements differ.

**What it cannot see:** a `square_mm` that is wrong, and a middle that is not at the usual place between the eyes.

## 5. Check it, each session

    python tools/calibrate.py --check <pictures> <file>.json

Six or more new pictures, of boards held anywhere two or more cameras see them, in the same five folders. For each camera it says how
far off it is in pixels and, when it no longer fits (`[check] most_off_px`), which camera moved and by about how much. It changes nothing.
Exit 0: it fits. 1: it does not, or a camera shared no board and was not checked. 2: refused.

- It names a camera only when at least three others still fit each other. Else it says that it cannot tell.
- **It does not show cameras that all moved together, or a moved screen.** When the frame the cameras stand on, the chair or the screen was
  moved, calibrate again.

## How it works
OpenCV finds the corners and solves each camera alone, to start from. Then all lenses, all places of cameras and all places of the board
are solved at once by least squares (`wl_xspectator/calibrate.py`), each camera's corners weighed by their own scatter, and a corner far off
counting less (Huber's weights). The marked boards are part of it with `held_mm` and `held_deg`, and the frame is first laid where all of
them fit best: the pictures say nothing of it. The solve ends when a full step would gain next to nothing. The errors come from the fit's own matrix.
`k1`, `k2` and `k3` are held loosely near 0 (`usual_k`), since a narrow lens hardly shows its `k3`.
