# The head fit (version 1)

From the points the face cameras saw in one set: where the head is, where it points, and how far off each number may
be (the head tracking design's §4, steps 4 and 5). It is a head direction, never where the eyes look. The answer is
the head of a pulse record (`signals-message.md`).

- **Its readings:** C++ `include/xspectator/head_fit.hpp`, which runs in a session, and Python
  `wl_xspectator/headref.py`, the reference, which solves the same least squares its own way. `tests/test_head_fit.py`
  runs both over the same sets.
- **It rests on** the calibration (`calibration.md`) and the animal's head shape (`head-shape.md`), and gives its
  angles in their frame: turn positive to the animal's left, nod positive up, tilt positive toward its right shoulder;
  `R = Ry(turn) Rx(-nod) Rz(tilt)`, a point `p` of the shape at `R p + t`.
- **It is tested in simulation only.** Nothing here was measured on an animal, and this file claims no accuracy.

## The settings

The signal file's `[head]` (`signals.md`). Each key is required, and none has a default.

| Key | Holds |
|---|---|
| `likelihood_floor` | 0 to 1: from this likelihood a keypoint counts as seen |
| `point_px` | above 0: how well the pose model places a point, one standard deviation along x or y, px |
| `points_least` | a whole number, 4 to 36: with fewer different points of the shape there is no head |
| `far_off` | above 2: a point more than this many of its errors from the fit is left out |
| `rounds_most` | a whole number, 1 to 1000: the most rounds of the fit from each start |

**`point_px` must hold the pose model's own bias too**, not only how much its points tremble. A model may place a
point wrong in the same way in every picture. A head shape from video cannot show that: its `error_mm` is chance alone
(`head-shape.md`). So `point_px` is measured against points that people marked, never against the model's own spread.

## At open

- With no calibration, no head shape or no `[head]`, there is a fit that finds no head and says why (below).
- **Only the face cameras are used:** the roles `face_left`, `face_right` and `face_front`. A keypoint is the point of
  the shape that has its name. Other keypoints are not used.
- **Refused by name:** a setting out of its range; a table whose `head.calibration` or `head.shape` is not the one
  given, or whose cameras have other roles than the calibration's; and a shape of which the face cameras' models
  together know fewer than `points_least` points (the points that none knows are named). A point that no model knows
  is otherwise not used.

## What is fitted

The six numbers with the least sum of squares: for each point seen in each camera, the distance in px from where it
was seen to where the head would put it, over that point's error.

- **A point's error, px:** `point_px` and the shape's `error_mm` as that camera sees it at the point's distance, added
  in quadrature. A mm is there `sqrt(sum / 2)` px, the sum being that of the squares of the pixel's six derivatives by
  x, y and z.
- **Far-off points are left out and counted.** First a point pulls no harder from 2 of its errors on. Then the
  farthest point beyond `far_off` is left out, one at a time, and the rest fitted again, until none is beyond it.
- **There is no head** when fewer than `points_least` different points remain, or when more than one in three of all
  points seen, or more than half of any one camera's, would be left out. A point seen by two cameras is one point
  here, and two in `head_used`.
- **Starts:** the last head found, and 14 fixed ones, turns 45 degrees apart from -135 to 135, nodded 30 degrees up
  and down. A start is dropped when it has not settled in `rounds_most` rounds. Settled: one more round would move the
  head by less than a ten-thousandth of its errors (a hundredth, while far-off points still pull less). The end with
  the least sum wins, each point counting at most `far_off` squared in it.
- **The last head is one more start and nothing else.** It never decides between two heads, and it is never sent
  again.

## When two heads explain the points

Few or nearly flat points in one camera fit two heads: the true one, and one tipped the other way. A single wrong
point can hold the head in a wrong place where few others speak against it. Both look good by themselves. So after the
best end is found, others are looked for from it:
- the head tipped the other way, for each camera;
- the head without each one of its points, and without each one of its cameras; every point is then let in or left out
  by what that head says of it.

**The rule.** Another head explains the points about as well when its sum is above the best one's by no more than
`far_off` squared, times the square of the best one's misfit where that is above 1: by no more than what one far-off
point adds. All such heads are then compared, those too that a start gave up at. **The head sent is the best one whose
own errors reach all the others:** each of the six numbers within 2 of the errors sent with it. With none, the head is
not measured, why 7. So where one point alone would make the answer much sharper, the less sharp answer is sent.

**A face seen from behind is no answer.** When left and right are swapped in all points of a picture, they fit a head
that turns its back to the camera, with the face seen through it. The head is not measured when more than one in three
of the points used lie on a side of the head turned more than 102 degrees from their camera. The sides are those of a
ball around a place behind the eyes, half as far as the shape's farthest point is from them.

## The errors

Each number is sent with three, each one standard deviation: **the total error** (`mm_error`, `deg_error`); in it **the fit's error** (`mm_fit`, `deg_fit`), the part that heads on other
points need not share; and in that **the noise** (`mm_noise`, `deg_noise`), the part that is new in each set.

**The last two come** from the fit's own matrix, **times the misfit where that is above 1**: `sqrt(sum / (2 n - 6))` for n points used. The fit weighs
each point by all that is not known of it (above); how that leaves the six numbers is then worked out for its two parts apart:
- **the noise** from `point_px` alone, each camera's own in each picture;
- **the fit's error** from `point_px` and the shape's `error_mm` together. **A point's error in the shape is one error, whichever cameras see it.** Two
  cameras that see the same ear do not halve what is not known of the ear. So `error_mm` counts as shared among the cameras. Taken as
  apart, the errors come out too small with three cameras (`test_the_claimed_errors_hold`).
- **The shape's errors are no noise:** the file is off by the same in every set (`test_the_noise_is_what_is_new_in_each_set`). With a shape from a scan
  they are the larger part of the fit's error; with one from video they are small.
- **They stay the same only while the same points and cameras are used.** When a camera or a single point comes or goes, or a point is left out, the head
  rests on other points with other errors, and jumps by a part of the fixed offset that the noise does not hold. **So two heads are compared by the noise
  only on the same points, and else by the fit's error** (`signals.md`, "How the errors enter").
- **"The rule" above compares heads by the fit's error,** as before the parts were told apart.
- **The angles' errors are worked out at the head found:** the same small error of direction is `1 / cos(nod)` times
  as large in the turn.
- **The limit of the angles.** At a nod of 90 degrees turn and tilt are one movement and cannot be told apart.
  **Beyond 75 degrees up or down the head is not measured, why 7**, also when it is seen well. The turn runs from -180
  to 180 and jumps between them.

**The total** is, for each number, the root of the sum of the squares of the fit's error (the noise and the shape's points) and of the
rest of the fixed offset:
- **in the angles,** the calibration's `direction_error_deg`, about the rig's axes, and the shape's `zero_error_deg`, about the head's own.
  Straight ahead they simply add to each angle's square. With the head turned or nodded each is a turn about another axis than the angle's,
  and is worked out at the head found;
- **in the place,** the calibration's `place_error_mm`, the shape's `zero_error_mm`, and what the calibration's error of direction moves a
  head by that is away from the usual place: 0.25 degrees over 100 mm are 0.4 mm;
- **the eyes' points count twice in the place** when the shape is from a scan: in the fit's error and in `zero_error_mm`, which comes from them.
  The place's total is then somewhat too large, never too small (XA-030);
- **the calibration's errors of place and of direction are taken as apart.** At the usual place nothing is missed by that. Away from it they
  hang together, and how is not stated; the record's shares, up to 60 mm away, hold without it;
- **the two files say what these assume** (`calibration.md`, `head-shape.md`).
- **The total does not get smaller by averaging,** nor with more cameras, below the fixed offset. A mean over many sets has the noise reduced
  at best, and only when it is new in each set.

**What is in neither:**
- `square_mm` that is wrong (`../calibrating.md`), and marks held worse than the board's file says;
- what a shape from video cannot know: skin is not bone (`head-shape.md`);
- a camera that was moved since;
- skin that moves over the skull.

## When there is no head, and why

The first that holds:

| Why | When |
|---|---|
| 5 not calibrated | there is no calibration |
| 6 not set | there is no head shape, or the signal file has no `[head]` |
| 3 model | the keypoints handed over are not as many as the table's |
| the lowest of 1, 2, 3 and 10 | no face camera was measured: the lowest reason among them, by their status, as for a signal. A camera not due counts as absent, without a reason; when all are, why 1 |
| 7 likelihood | too few points were seen, or no one head can be told from them, by any rule above |

A head not measured has no number, no camera and no count. `head_flags` says that the shape is provisional in either
case.

## What it cannot see

All in simulation, on the fixture's invented head and cameras, with the fixture's settings. `tools/measure_head.py` counts
how often; its record is under `docs/measurements/simulation/`.
- **Several points wrong in the same way.** One wrong point, a swapped pair, or all of one camera's points swapped are
  left out or give no head, with few exceptions. Several points that the model guesses where it cannot see them, each
  with a high likelihood, sometimes give a head further off than its errors say. `likelihood_floor` is what keeps such
  points out.
- **A second head that no start leads to.** The reference looks from more starts, and seldom, in simulated sets with
  a swapped pair, it finds one that C++ does not. It then says not measured, where C++ sends the better of
  the two.
- **With `points_least` at 4,** four points leave nothing to check them by. 6 or more is safer.
