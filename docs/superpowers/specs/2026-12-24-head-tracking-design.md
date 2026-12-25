# Head tracking without a head post: design

**Status:** approved by the PI, 2026-12-24. Nothing is ordered from it, and it allows no head-free animal (§3).
**Changes** the design of 2026-12-16 in §3.1 (a fifth camera), §3.2 (lamps), §4.4 (new signals), §4.5 (looking away) and §8
(calibration), and the Basler draft of 2026-12-24.

Marks: **(PI)** decided in dialogs on 2026-12-24. **[call]** mine, to correct while reading. COMPUTED: worked out on an assumed
head and geometry, never measured. ASSUMED: a starting number. TARGET: a goal, not a promise.

## 1. What it is for
An animal sits in the chair without a head post and moves its head freely (PI). The eye tracker is made for a fixed head and
cannot follow. This gives instead where the head is and where it points, for four uses (PI): where the animal is facing,
tasks that react to it, head movement as data, and training toward head fixing. **Nothing is worn on the head (PI).**

**Not in it:** gaze. Head direction is not where the eyes look, and no name or file may call it gaze. **It would be a failure
if** a rough angle passed for a good one, or if a head-free session ran with infrared limits worked out for a fixed head.

## 2. The cameras
| | Where | Lens | View |
|---|---|---|---|
| Face left, right | **60° to each side, at eye height (PI)**, 40 cm (ASSUMED) | **12 mm (PI)** | **17.5 x 17.5 cm, a square picture (PI)**: 1520 x 1520 |
| **Front, new (PI)** | above the monitor, about 25° up, 60 cm (ASSUMED) **[call]** | **25 mm (PI)** | 20 x 17 cm |
| Body left, right | as planned | 8.5 mm | as planned |

Views are COMPUTED for 3.45 µm pixels. The square picture has the pixels of the planned 1920 x 1200 one.
- **It runs in every session (PI),** 100 pictures a second on the face cameras' trigger, **smaller pictures (PI)**: 1224 x 1024,
  the sensor's pixels joined two by two **[call; whether this camera can is UNVERIFIED]**. About 0.17 mm a pixel.
- **The front view is close (PI):** the face is cut off when the head moves about 8 cm sideways or sinks 6 cm.
- **The fiber:** about 8.7 of 10 Gb/s with all five (COMPUTED). The four-hour bench test becomes one of five cameras.
- **The graphics card:** a fifth picture a set is a quarter more work. On the one card timed, four fit at 100/s only at 640 x 400;
  five must be timed before the camera is ordered. If they do not fit, XA-005 comes first.
- **With the stereoscope in, its mirrors hide the eyes, nose and mouth from all three face cameras** (COMPUTED from the
  stereoscope's drawing). In those sessions **there are no face signals (PI)**: the session's setup says that the stereoscope is
  in, the three cameras have the status "blocked", which is neither a fault nor lost, and every signal that needs the face is
  "not measured: blocked". Drowsiness then rests on the eye tracker. Body cameras and microphones work as usual.
- **The microphones** hang just above the side face cameras, about 40 cm from the head **[call: the PI said "either by the side
  cameras or by the screen"; here they are nearer the mouth and farther from the speakers]**.
- **The cardboard mock-up** gains all of this, and checks that nothing hangs in the animal's sight or reach.

## 3. Light: WELFARE
The infrared limit so far holds for eyes at one place. A free head can come closer to a lamp.
- **The eye lamp stays off in head-free sessions (PI, as a design).** It is lit only in a session declared head-fixed. With no
  declaration, or a broken one, it stays dark.
- **The choice on wl-xcon's session form is enough (PI, 2026-12-25; it replaces the second confirmation on screen of
  2026-12-24).** "Head fixed" lights the eye lamp as the session opens. The choice holds for the whole session: a restart of any
  program or of the eye box never brings light back in a head-free one. What remains, and the PI knows it: one wrong click can
  light the eye lamp on a free head, and no device notices that, nor a head released in the middle of a head-fixed session.
- **The behavior lamps light in any open session, whatever the head's state (PI, 2026-12-25, as wl-xgaze reports it),** but stay
  dark in every session until the PI has seen their light at the nearest place the eyes can reach, computed and then measured,
  with the eye lamp off and at 70 W/m², and has said yes. We owe wl-xgaze that place and the light there.
- **The behavior lamps' limit holds at the nearest place the eyes can reach in the chair,** measured on the real chair, in both of
  the lamps' modes, worst case and electronics included. A mode that does not meet it there is not used head-free. It is
  worked out when the lamp is chosen (on hold until Basler answers) and then measured there.
- **There is no automatic check of how close the head is (PI: "No check. Unlikely.").** That is why the limit itself has to hold at
  the nearest place.
- **Nothing here switches a lamp. The PI approves the measured light, as built, before any head-free animal.** This document
  approves nothing for an animal.
- **The eye cameras keep running in the dark, their pictures not saved [call]:** their exposures give our pictures the finer time.
  New work for wl-xgaze: today its tracker would report the eyes as lost and the lamp as dim.

## 4. From pictures to a head
1. **Points.** The model finds each face point in the front and side pictures, as now.
2. **One calibration for all cameras together,** in one right-handed frame fixed to the rig: origin at the usual place between the
   eyes, **x to the animal's left, y up, z from the animal to the screen**. The screen's corners are in it. It replaces calibration by
   pairs; the pairs' 3D points come from it too. Done at setup, checked each session, redone when the check fails.
3. **The animal's head shape:** the same points in 3D, on its own head. **Only points that hold still on the skull:** eye corners, bridge
   and tip of the nose; with less weight the brow, the ear bases and the crown. Never the mouth or the chin.
   - **From its MRI or CT scan (PI):** a person marks the points on the scan's skin surface.
   - **Until there is a scan (PI):** learned from its first videos, from moments when several cameras see the face well. It is
     **"provisional"** on the page, in the messages and in the files.
   - Either is accepted by a person before use, and has a version. A new one never changes old files.
4. **Fit.** The head shape is placed so that it best matches every point seen by any camera, each counted by its likelihood. One
   camera with enough points is enough; more make it better. A point far off the fit is left out and counted.
5. **The answer:** position in mm, and three angles in degrees, each **with its own error (PI)**, how many points and which cameras
   it rests on. **Turn** is positive to the animal's left, **nod** positive up, **tilt** positive toward its right shoulder; the head's
   rotation is R = Ry(turn) Rx(-nod) Rz(tilt).
- **One zero, the skull's (PI):** all angles are 0 when the skull's horizontal plane (lower edge of the orbits and the ear canals)
  is level and points at the screen. A provisional shape takes it from the same points as seen on the skin. **No task finds a "facing"
  offset (PI)**, so facing may be off by a fixed amount for each animal. Drawn areas should leave room for that.

**How exact** (COMPUTED on an assumed head: steady points placed to 1 mm across the view, the others to 1.5 to 4; the worst angle;
blur included):

| | Straight | Turned 60° | Turned 90° |
|---|---|---|---|
| Usual place | about 2° | about 2° | about 3° |
| 6 cm lower | about 2.5° | about 2° | 3 to 4° |
| 8 cm lower | about 2.5° | about 2.5° | 4 to 12° |
| Side cameras alone, usual place | 5 to 6° | about 2° | 3 to 4° |
| Front camera alone, usual place | about 5° | 6 to 8° | no angle |

The TARGET is a few degrees (PI). No published angle accuracy was found for macaques without markers. One study compared the
head's position in a room-sized cage: 6.8 cm median error (doi 10.1038/s41467-020-18441-5).

## 5. What a task can use (PI: all four)
New kinds of named signals, each on, off or not measured, with the reason:

| Kind | On when |
|---|---|
| `facing` | the line from between the eyes, straight ahead of the skull, meets the screen inside a drawn area |
| `head_still` | position and angles stayed within set ranges for a set time |
| `head_in` | the head is inside a box in space |
| `head_turning` | it turns faster than a setting; either way, toward the screen's center, or away from it |

- **Each has `error_most`:** above it the signal is "not measured: too rough", a new reason. No number has a default.
- **Turned away (PI):** when the face is lost, two signals, `turned_left` and `turned_right`, say the side, from the last direction and
  from which side camera still sees part of the head. If those disagree or are missing, both are not measured. No angle is given.
- **"Looking away" on the behavior page** now has its source: facing outside the whole screen for a set time, or turned away.
- **None of this gives a reward or stops anything.** A task in wl-xcon may use the signals as it uses the others.

## 6. For training toward head fixing
At a session's end, a short summary for each animal: the share of time the head was inside the box, how long it was held still at a
stretch, and how often it turned away, beside the last sessions. It informs a person and decides nothing **[call: the first
measures]**.

## 7. Where it goes
- **Messages.** The signals message goes to **version 2, now, before wl-xcon builds its reader**: five cameras, a "blocked" status, the
  head (position, angles, errors, points used, provisional or not), the two new reasons (blocked, too rough). To stay
  within one 8192-byte message, a camera may have at most 36 keypoints instead of 48 **[call]**. The page message, the rig file
  and the frame files follow from four to five cameras. XA-010's "not due" goes into the same version.
- **Files.** The head goes beside the keypoints, with the shape's and the calibration's version, so the angles can be worked out again.
- **The page.** A fifth picture, and one row with a small drawn head that points where the head points, its error written beside it. A
  sketch goes to the PI before it is built **[call]**.

## 8. Approaches considered
- **Wider lenses on the two side cameras, no fifth camera:** the least hardware, one view fewer. **Swapping lenses:** a new calibration at
  every swap. **A fifth camera (PI):** keeps the fine face detail, at the price of a camera, a port and work for the card.
- **Fifth camera from above:** best for turning, weak for nodding. **In front (PI):** sees the mouth and both eyes straight on.
- **Side cameras.** Close-up (16 mm): the face leaves the picture when the head sinks 6 cm, and errors grow to 5 to 9°. Wide (8.5 mm): the
  most room, half the detail. **12 mm with a square picture (PI):** three quarters of the close-up's detail, and room below.
- **Side cameras 25° below eye height** would see under the stereoscope's mirrors, past the neck plate. **At eye height (PI):** the better
  view without it, and no face signals with it.
- **A network that gives angles straight from a picture:** needs true angles to learn from, which nobody has for these animals, and it
  cannot say which points it used. **Points and a rigid head [call]:** every step can be checked.

## 9. How we know it works
- **In simulation first:** a drawn head with known position and angles, seen by five cameras, points hidden and noisy. The angles
  agree with the truth within the error they claim: about 95 of 100 within twice it.
- Never an angle from too few points; a point swapped left for right is left out; a wrong or provisional shape is always marked.
- **On the bench, no animal:** a model head with marked points, on a stage turned by known angles, over the whole space. It tests the
  cameras, the calibration and the fit, not how well points are found on a real face.
- **On an animal, before a task relies on an angle:** in head-fixed sessions the head does not move, so the angles must hold still; and
  the angles from the front camera with one side camera must agree with those from the other side, within their errors.
- **Head-free, with an animal:** only after §3's approval.

## 10. What it asks of others
- **wl-xgaze:** the eye lamp dark unless the session is declared head-fixed, through any restart; the eye cameras running in the dark; a
  fifth trigger output, barcode output and fused supply (about 26 W for five, COMPUTED). It answered on 2026-12-24 that this fits.
  The front camera needs its own cable; its length waits for the eye box's place.
- **wl-xcon:** the declared kind of session, sent to the eye box and to us; whether the
  stereoscope is in; signals version 2.
- **wl-xpreproc:** a fifth video and the head's rows, before the file formats freeze.
- **wl-xeval:** face points marked in front pictures too; the tool to mark points on a scan can live there or here, to be agreed.
- **The PI:** one more camera, lens, filter and cable a rig on the tentative list. Nothing is ordered.
