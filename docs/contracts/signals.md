# Named signals and sound features (contract, version 1)

How keypoints, the head and the acquisition card's channels become named signals, each **on**, **off** or **not measured**
with its reason, once a set (the design's §3.4 and §4.4). The states go out in the signals message
(`docs/contracts/signals-message.md`) and their onsets and ends are strobed as task events by wl-xcon
(`docs/asks/wl-xtasks.md`).

- **Its readings:** C++ `include/xspectator/signals.hpp`, `sound.hpp` and `daq.hpp`; Python `wl_xspectator/signalsref.py`,
  the reference and the judge. `tests/test_signals.py`, `tests/test_head_signals.py` and `tests/test_sound.py` run every rule
  through both and require the same states, reasons and counts.
- **No list of signals ships** (the plan's Call 14; the PI settles the list with the first task that needs one).
  `tests/fixtures/signals/example.toml` holds the design's §4.4 examples as **a test fixture, not a list**: its names,
  places and thresholds are test data. `tests/fixtures/signals/head.toml` does the same for the head; every number in it is
  ASSUMED.
- **Every number is a console setting**, `signal.<name>.<key>` or `sound.<key>`, read from a signal file. **None has a
  default**: a key left out is refused by name. The tables below are read by `tests/test_signals.py`.

## The signal file

A TOML file with these tables and nothing else:
- `[sound]`: the sound's settings (below).
- `[pairs]`, optional, with two keys: `floor`, the likelihood, 0 to 1, from which a keypoint gives a pair's 3D point, and
  `far_off`, above 0: by how many errors the two cameras' lines may miss each other for the point to be given
  (`calibration.md`). With a calibration and a pair that has points, a file without them is refused by name,
  `pairs.floor` or `pairs.far_off`.
- `[head]`, optional: how the head's place and direction are fitted, with the five keys of `head-fit.md`: `likelihood_floor`,
  `point_px`, `points_least`, `far_off` and `rounds_most`. Each is refused by name, as `head.point_px`, when it is missing, unknown or
  out of its range. Without the table there is no head: every record says not measured, not set (6).
- `[signal.<name>]`, one per named signal. Every signal of the message's table has one and the file has no other; the
  states go out in the table's order. A name is 1 to 16 bytes, as every name in the table.

Each signal has `kind`, one of the kinds below, and the keys its kind lists, each required, and no other key. Numbers
may be written as whole numbers or decimals; `true` and `false` are not numbers.

| Kind | On when | Keys |
|---|---|---|
| `inside` | the keypoint lies inside the polygon (px of its camera, even-odd rule) | `camera`, `keypoint`, `polygon`, `floor`, `on_after_ms`, `off_after_ms` |
| `apart` | the two keypoints are farther apart than `ratio` times the reference pair | `camera`, `keypoints`, `reference`, `ratio`, `floor`, `on_after_ms`, `off_after_ms` |
| `seen` | the keypoint's likelihood is at or above `floor` | `camera`, `keypoint`, `floor`, `on_after_ms`, `off_after_ms` |
| `present` | at least `share` of the listed keypoints are seen (likelihood at or above `floor`) | `camera`, `keypoints`, `share`, `floor`, `on_after_ms`, `off_after_ms` |
| `moving` | the median speed of the listed keypoints over `window_ms` is above `speed` reference distances a second | `camera`, `keypoints`, `reference`, `window_ms`, `speed`, `floor`, `on_after_ms`, `off_after_ms` |
| `sound` | the sound feature is above `above` | `feature`, `above`, `on_after_ms`, `off_after_ms` |
| `any` | any of the signals in `of` is on | `of`, `on_after_ms`, `off_after_ms` |
| `all` | every signal in `of` is on | `of`, `on_after_ms`, `off_after_ms` |
| `facing` | the head line meets the screen inside `area` | `area`, `error_most`, `on_after_ms`, `off_after_ms` |
| `head_still` | the head stayed within `within_mm` and `within_deg` for `for_ms` | `within_mm`, `within_deg`, `for_ms`, `error_most`, `on_after_ms`, `off_after_ms` |
| `head_in` | the head's place is inside `box` | `box`, `error_most`, `on_after_ms`, `off_after_ms` |
| `head_turning` | the head turned faster than `faster_deg_s` over `window_ms`, the way asked | `faster_deg_s`, `window_ms`, `way`, `error_most`, `on_after_ms`, `off_after_ms` |
| `turned` | the head is turned away to `side`, also when the turn has hidden the face | `side`, `from_deg`, `last_ms`, `error_most`, `on_after_ms`, `off_after_ms` |

What each key holds:

| Key | Holds |
|---|---|
| `kind` | the kind's name |
| `camera` | a camera's role in the table; or a pair's name, whose inputs are then its 3D points (the pair's `points`) |
| `keypoint` | one keypoint's name, of that camera |
| `keypoints` | keypoint names of that camera: two for `apart`, one or more for `present` and `moving` |
| `reference` | two keypoint names of that camera, whose distance is the unit |
| `polygon` | three or more `[x, y]` corners, px |
| `ratio` | 0 or more |
| `share` | above 0 and at most 1 |
| `window_ms` | above 0; `head_turning`: at most 60000. It must reach the camera's picture before (below) |
| `speed` | 0 or more, reference distances a second |
| `feature` | a sound feature's name in the table |
| `above` | the feature's unit (dB) |
| `of` | names of other signals of the file; none names itself, and none goes round in a circle |
| `floor` | the likelihood floor, 0 to 1 |
| `on_after_ms`, `off_after_ms` | 0 or more |
| `error_most` | above 0: with a larger error of the head the signal is not measured (11). Degrees; mm for `head_in`; for `head_still` both, each of the six numbers against it in its own unit |
| `area` | three or more `[x, y]` corners on the screen, mm from its center as the animal sees it: x to its right, y up |
| `within_mm`, `within_deg` | above 0 |
| `for_ms`, `last_ms` | above 0, at most 60000 |
| `box` | two opposite corners `[x, y, z]`, mm in the rig's frame (`calibration.md`: x to the animal's **left**), different in each of the three |
| `faster_deg_s` | above 0, degrees a second |
| `way` | `any`, `toward` or `away`: from the screen's center |
| `side` | `left` or `right`, the animal's own |
| `from_deg` | above 0, at most 180: from this turn on the head counts as turned away |

`floor` is a key only of the kinds that read keypoints: the others have nothing it could apply to.

**The arithmetic,** the same in both readings, in double precision from the message's f32 keypoints:
- Distances are `sqrt(dx * dx + dy * dy)`; `apart` is on when `d > ratio * d_ref`, so a reference of 0 needs no
  division.
- `moving`: the window is `W = ceil(window_ms * rate_hz / 1000)` sets. Each listed keypoint's speed is its distance
  from where it was at `s'` over `(s - s') / rate_hz` s, where `s'` is the oldest set from `s - W` to `s - 1` whose
  inputs were all measured. The median of the speeds (the mean of the two middle ones for an even count) is compared with
  `speed * d_ref`, the reference distance now. **With no such set no speed is known, and the signal is not measured**, never
  off: with the lowest reason of the window's sets, or 1 when there is none (a run's first picture, or sets that never
  came). **A window lost only in part is judged** from the oldest set left in it. When that is only a set or two back, the points'
  noise alone can look like a speed, and turn the rule on, not off; `on_after_ms` is what keeps that out.
- `present` is on when the keypoints seen are at least `share * n`.

## The head

Five kinds read the head of the set (`head-fit.md`): where the skull points, **never where the eyes look**. They need a
calibration, a head shape and `[head]`, a face camera in the table, and `turned` both side ones. The table must name the
calibration and the shape they are given: else `Signals` refuses, as `head.calibration` or `head.shape`.

**How the errors enter.** Each number of the head comes with three errors, each one standard deviation: the total, in it the fit's, and in that the noise
(`signals-message.md`).
- **What is judged against the world uses the total error:** `facing`, `head_in` and `turned`.
- **What is judged as a change compares heads,** `head_still` and `head_turning`. **Heads on the same points are compared by the noise:** the same
  keypoints of the same cameras at or above the `[head]` floor, and none left out in either (`signals-message.md` says how a record tells). As many points are not enough. Any others are compared by the fit's error, since the shape's points are off by other amounts, and that does not cancel. The two
  errors are taken as independent: on the safe side, since the points they share make the true difference smaller.
- **An error above `error_most`** makes the signal not measured, too rough (11). It is held against the error that the comparison goes by. In one set that is the noise; when the
  heads compared do not all rest on the same points, it is the fit's error, of each of them.
- Below it, the condition is judged by the numbers as they are, but noise never counts as a movement: a difference of two heads is one only from 5 of its own standard
  deviations beyond the setting (`kBeyondNoise`).

- **`facing`.** The head line starts at the head's place and points to `(sin turn × cos nod, sin nod, cos turn × cos nod)`; a
  tilt does not move it. It is on when the line meets the screen's plane inside `area` (even-odd rule), and off when it meets
  it elsewhere, runs along the plane, or points away from it.
  - **Its error** is that of the direction as seen on the screen, in degrees: the larger of the turn's and the nod's error, the
    largest error of the place as an angle at the head's distance to the screen's center; the root of the sum of their squares.
    The calibration's errors and the shape's zero are in these total errors already, and are not added again.
  - **The error decides only whether it is measured.** A line that meets the area is on even when its error could put it
    outside, and one just outside is off though it could be inside. A task that must be sure makes its area smaller.
  - **A provisional shape** (from video) is allowed. Its zero was marked on skin, not bone, and the total error does not hold
    what that adds (`head-shape.md`): `facing` may then be off by more than its error says, by the same amount in every set.
- **`head_in`.** On inside the box, its faces included. Its error is the largest of the three of the place.
- **`head_still`.** Over the last `for_ms`, each of x, y, z, turn, nod and tilt (the angles the short way round) stayed within
  its `within`, from lowest to highest. **Off** as soon as one moved by more than that and by 5 errors of a difference more (`5
  × √2 × ` the largest error in that time). In between it cannot be told: not measured (11).
  - **By which error:** first the heads that rest on the same points as the last one, by their noise: a movement among them is off, whatever the others say. Then all heads of the
    time: by their noise when all rest on the same points, else by the fit's error, for which one set on other points is enough.
  - **A fast turn can read "not measured" here while `head_turning` says "on":** "off" is promised only from `within + 5 × √2 ×` the fit's error. With a scan's shape and the side
    cameras alone (a largest fit error of 1.2 to 1.8 degrees a session in simulation) that is 18 to 23 degrees within `for_ms` when `within_deg` is 10; a head at 100 degrees a second turns 20 in 200 ms. It is never "on" for that.
  - **It is on only when the head was measured, and well enough, in every set of the time that a face camera was due in,** back
    to the first such set at or before `for_ms` ago. **No other gap is allowed, not one set:** what the head did there is not
    known. A single set without a head so takes "still" away until it is older than `for_ms`.
  - **A set no face camera was due in is no gap:** one in which every face camera not blocked has status 5, or, for a set that
    never came, one whose number no such camera's `every` divides.
  - **With a gap it is not measured,** with the lowest reason in the time: a head's own, too rough (11), and 1 for a set that never
    came or lies before the run. A movement that is seen across a gap is still one: off.
- **`head_turning`.** The turn now against the oldest head of the last `window_ms`: `any` takes how far apart they are, the
  short way round; `toward` and `away` how much nearer to, or farther from, the direction of the screen's center the turn is,
  both seen from where the head is now. **On** when that is more than `faster_deg_s` times the time between them and 5 errors
  of the difference more; not measured (11) between the two; else off. The error is the noise when the two rest on the same points, else the fit's. When it is faster than that by the
  numbers, but the two rest on different points, the oldest head of the window on the same points as the last one can show it too, by the noise and over its own time. So a short window needs a faster turn: at 0.8 degrees of
  error, 200 ms adds 28 degrees a second. A nod is no turn. With no earlier head in the window it is not measured, with the
  lowest reason of the window, or 1.
  - **A fast turn can read "not measured" (11) here too:** as the head turns, or a camera comes and goes, it rests on other points, and then the turn must pass by 5 of the fit's larger errors. In simulation, with a scan's
    shape and the front camera in every second set, a head at 100 degrees a second was "on" in 96.6 of 100 sets for 50 degrees a second over 200 ms, and in 84.8 in the lowest of 20 trial rigs.
- **`head_turning` is not judged over a gap** longer than its window: what is on the other side of one is not compared.
- **`turned`.** While the head is measured, on when its turn is `from_deg` or more to `side`, and off otherwise. **When no head
  is found,** it is told from what is left, and both of these must hold:
  - the last head measured well enough was turned by `from_deg` or more, at most `last_ms` ago;
  - the side camera of that side sees more steady points of the head than the other side's: points of the shape, at or above
    the `[head]`'s `likelihood_floor`. So at least one is seen: **an empty chair is never "turned away".**

  Then that side is on and the other off. When they disagree, or no last head is recent enough, both sides are not measured,
  with the head's reason. **Both side cameras must have been measured in this set.** One that gave no picture (lost, late,
  blocked, not due) does not see fewer points, it says nothing: both sides are then not measured, with that camera's reason (the
  lowest, when both are out), or the head's when the camera was only not due. From about 168 degrees on both side cameras see as much of the simulated head, and it is not measured.
- **Reasons, in this order:** every face camera blocked (10); no calibration (5); no shape or no `[head]` (6); the head's own;
  too rough (11).
- **When no face camera is due** in a set, all five keep their state, as below. One that is blocked is never due.

## When a signal is not measured, and why

A signal is **not measured** (state 2) when any input it reads is, and then says why, by the message's codes:

| Why | When |
|---|---|
| 1 camera | its camera's slot has status 1 (no frame) or 2 (camera lost); or it has not been due since the run began |
| 2 lamp | its camera's slot has status 3 (lamp wrong) |
| 3 model | its camera's slot has status 4 (no model) |
| 4 sound input | its sound feature is NaN |
| 5 not calibrated | it reads a pair's 3D points: no rule reads them yet, even with a calibration (the plan's Call 15) |
| 6 not set | its sound feature is NaN because the feature's band has no edges set |
| 7 likelihood | no head could be told from the points (`head-fit.md`); or a keypoint whose place it reads has a likelihood below `floor`, or a place or likelihood not finite |
| 10 blocked | its camera's slot has status 6 (blocked); for the head's kinds, every face camera's; for `turned` with no head found, a side camera's |
| 11 too rough | the head's error is above `error_most`, or too large to tell a movement from noise |

The head's kinds have 1, 2, 3, 5, 6 and 7 from the head itself (`head-fit.md`).

- **The lowest reason wins** when several hold at once. A camera that was not measured gives no keypoint, so the reason is
  then the camera's own and never "likelihood".
- **Not due is not a reason.** In a set in which its camera is not due (status 5), nothing of a signal is judged: it keeps
  its state, its reason, its pending hold and its `changes`, whatever the keypoints hold. A due frame that is missing is
  status 1, and ends the signal as always.
- **Blocked** (status 6) is what the rig's setup says, whatever the picture shows: the stereoscope is in
  (`[session] stereoscope` of the rig file) and the camera is one it stands before (`blocked_by_stereoscope`).
- `seen` and `present` read likelihoods, not places: a keypoint below the floor makes them off, not "not measured".
  They are not measured only for their camera's status.
- `any` is on when one of its signals is on, whatever the others are; otherwise not measured when one is, with the
  lowest of their reasons; otherwise off. `all` is off when one is off; otherwise not measured when one is; otherwise
  on. Both read the states their signals give this set, after those signals' own holds: one whose camera is not due gives
  the state it keeps. Only when nothing that any of its signals reads was due does an `any` or `all` keep its own.
- Inputs of the wrong length: the keypoints' make their signals not measured for the model (3), the features' for
  the sound input (4). An `out` of the wrong length is left as it was.

## Holds, and counting changes

Each signal's state follows its rule's condition with two holds, in sets: `k_on = ceil(on_after_ms * rate_hz / 1000)`
and `k_off = ceil(off_after_ms * rate_hz / 1000)`.
- **Off to on:** the condition has been true from set `s0` and `s - s0 >= k_on`. A hold of 0 turns on in the set it
  begins.
- **On to off:** the condition has been false from `s0` and `s - s0 >= k_off`.
- A condition that goes back before its hold is met starts the hold over.
- **A not-measured stretch clears the hold:** after it, the signal is off until its condition has been true for its
  full `on_after_ms` again, so a gap inside an "on" is never on or off, and is followed by "off" for `k_on` sets
  (preflight's reading of the plan). A run starts the same way.
- **`changes`** counts each onset (to on) and each end (from on, to off or to not measured), running over at 65536.
  It is odd exactly when the signal is on. The record in which it moved is the set of that change.
- Sets are counted by their numbers, so a set pose skipped still counts as time, and so does one the camera was not due
  in: a hold is as long in ms at every rate. It is met in a set that is judged, so at half rate up to two sets later than
  at full rate: one until the camera sees the change, one until it is due again.
- **`moving` at a lower rate:** a set not due has no place, and a speed is always over the time between the two places it
  is of. With a window that does not reach the camera's picture before there is never an earlier place, and it would never be
  measured.
- **So a time that does not reach the picture before is refused at open,** by name, as `signal.<name>.window_ms`. `Signals` is
  given how often each slot is due (the rig file's `every`), and `ceil(ms * rate_hz / 1000)` sets must be at least that: for
  `moving` its own camera's; for `for_ms`, `last_ms` and `head_turning`'s `window_ms` the smallest `every` of the face cameras,
  for between two sets with one due lie at most that many.

## Sound features

Computed for each set from the samples placed in its window: from the exposure's start less `sound.window_ms` to its
end plus `sound.window_ms`, both ends in. MIC is the left microphone, MIC2 the right (the design's §3.4, in that
order). In order, as the message's table names them:

| Feature | What, in dB | Reads |
|---|---|---|
| `level_left` | `10 log10(mean(x^2))`, x in V: the RMS level re 1 V | MIC |
| `level_right` | the same | MIC2 |
| `side` | `level_left - level_right`: above 0, the left is louder | MIC, MIC2 |
| `band1_left`, `band1_right` | power between `sound.band1_low_hz` and `_high_hz` | MIC; MIC2 |
| `band2_left`, `band2_right` | power between `sound.band2_low_hz` and `_high_hz` | MIC; MIC2 |
| `loudness` | the larger of the two levels | MIC, MIC2 |
| `shaking` | power above `sound.shaking_high_pass_hz` | ACC |

- **Band power:** with the window's N samples and their DFT `X_k = sum_n x_n exp(-2 pi i k n / N)`, the power is
  `(1 / N^2) sum w_k |X_k|^2` over the bins `0 <= k <= N / 2` whose frequency `k * rate_hz / N` lies in the band
  (edges in), with `w_k = 1` for `k = 0` and for `k = N / 2` when N is even, and 2 otherwise. A sine of amplitude A
  whose band holds it gives about `10 log10(A^2 / 2)`. `shaking` is the same sum over the bins above its frequency.
- Powers are taken as at least 1e-20 (-200 dB), so every measured feature is finite.
- The bins are `rate_hz / N` apart, N the window's samples: about 45 Hz for a 22 ms window. A band or a high pass
  narrower than that holds one bin or none, and `shaking` with a high pass below it removes only the mean: it is then
  the power above the window's mean, and a sway slower than the window is seen only in part.
- **Not measured (NaN):** a channel's features when the window is not covered, or when any of its samples there is
  not measured (the sentinel, below); `side` and `loudness` when either level is; a band's two features when that band
  has no edges set ("not set", why 6 in a signal). **A window is covered** when it holds at least one sample, the card
  gave a sample just before it and one just after it, and no sample is missing from the first to the last of those.
- **The card's cost** is a band's bins times the window's samples (one Goertzel filter a bin). Its time is a TARGET,
  measured with the path's (the plan's Task 8, `tools/measure_path.py`).

**The `[sound]` settings:**

| Key | Holds |
|---|---|
| `window_ms` | above 0 |
| `shaking_high_pass_hz` | 0 or more, below the card's Nyquist frequency |
| `sentinel_tolerance_v` | above 0; 0.05 in the fixture (ASSUMED, the plan's Task 7) |
| `sentinel_hold_ms` | above 0; 20 in the fixture (ASSUMED, the plan's Task 7) |
| `band1_low_hz`, `band1_high_hz` | optional, both or neither: 0 or more, low below high, high at most the Nyquist frequency |
| `band2_low_hz`, `band2_high_hz` | the same |

### The −5.0 V sentinel

The sync box sends −5.0 V for "not measured" (the design's §3.4). Sample by sample, for MIC, MIC2 and ACC, with
`H = ceil(sentinel_hold_ms * rate_hz / 1000)` samples:
- A sample is **in the band** when `|x + 5.0| <= sentinel_tolerance_v`.
- **H samples in a row in the band** make the channel not measured, from the first of them.
- It stays not measured, sample after sample, **until H samples in a row out of the band**; those H are not measured
  either, and the next is measured.
- So a loud sound clipped at −5.0 V for less than H samples is sound, never the sentinel.
- A block that does not follow the last one starts both counts again.
- A window's features are final once `sentinel_hold_ms` of samples past it have come.

### Placing samples in time

A block arrives at `arrived_ns`. Its sample i of F is placed at `arrived_ns - delay_ns - floor((F - 1 - i) * 1e9 /
rate_hz)`, where `delay_ns` is the card file's `delay_ms` in whole ns (`floor(delay_ms * 1e6 + 0.5)`). **Until the
card's delay is measured, the file has no `delay_ms`**, `delay_ns` is 0, sound is placed by arrival alone, and
`features` says so: the record's flag bit 1. A placed time never goes back: one at or before the sample before it is
placed 1 ns after that one.

**One time for all channels of a frame.** A card with one converter reads a frame's inputs one after another, in the order
of `channels`, so the input at place p of `width` is read later than the first by up to `floor(p * 1e9 / (rate_hz *
width))` ns (`DaqFacts::offset_ns`; ASSUMED: the inputs are spread evenly over the frame). That is always less than one
sample's time, 20 µs at 50,000 a second. **No placed time holds it**, not sound's and not the pulse's or the breath's: every
channel of a frame is placed at the frame's one time, above. Which input that time truly is of belongs to the card's delay,
and is not known before the delay is measured.

## The acquisition card

**Its file,** `daq/<model>.toml` (`daq/example.toml` is AN EXAMPLE, NOT A CHOICE): every key required but
`delay_ms`, and no other.

| Key | Holds |
|---|---|
| `name` | the card's name |
| `rate_hz` | samples a second, each channel; above 0 |
| `volts` | `[least, most]`, the range it is set to, least below most |
| `channels` | `MIC`, `MIC2`, `ACC` and `BARCODE_RAW`; `PULSE`, `BREATH`, either, both or neither; and `GROUND`, right before `PULSE`, or not. Each at most once, in the order the card reads them, which is their order in a frame |
| `delay_ms` | optional: from a block's last sample to its arrival here, once measured; 0 or more |

The number listed, 4 to 7, is the card's **`width`**. `PULSE` and `BREATH` are `beats-and-breaths.md`'s. `GROUND` is a
grounded input, read right before the pulse so that nothing of another channel leaks into it; it counts in `width`, is kept
in the data file, and is used by nothing. Where it stands is not checked: it does its work only right before `PULSE`.
Sound reads its three channels wherever they stand, and gives the same numbers, bit for bit, on any of these cards.

**`Daq`** (`include/xspectator/daq.hpp`) is shaped as wl-xeyes' camera interface: `open`, `arm`,
`next(wait) -> Block | Waited | Lost | Ended`, `stop`, and open again to start over; nothing allocates after `arm`.
`SimDaq(facts, blocks, faults)` plays blocks drawn beforehand, round and round; `FileDaq(path)` plays a data file.

**The card's data file** (`FileDaq`, written by `wl_xspectator/simsound.py`), little-endian:

| Offset | Bytes | What |
|---|---|---|
| 0 | 4 | `XSDQ` |
| 4 | 2 | version, 2 (u16) |
| 6 | 2 | reserved, 0 |
| 8 | 4 | J, the header's length (u32) |
| 12 | J | the header: UTF-8 JSON, below |
| 12 + J | 4 x `width` per frame | the samples, frame after frame: `width` f32 volts, laid out by `channels` |

The header is `{"name", "rate_hz", "volts", "channels", "delay_ms" (only when stated), "block_frames", "start_ns",
"lag_ns"}`: the card's facts as its file states them, the frames in a block (the last block may be shorter), the time
of sample 0, and the lag from a block's last sample to its arrival. Block k of F frames, starting at frame j, arrives at
`start_ns + lag_ns + floor((j + F - 1) * 1e9 / rate_hz)`. A reader refuses any other magic, version or reserved
bytes, a header missing a key or holding another, and a length that is not a whole number of frames.
**Version 1**, always four floats a frame, is refused by name (`version`): make such a file again.

## The replay files (tests only)

`tests/cpp/replay.cpp` (`xspectator_replay`) runs a signal file over sets written by `tests/signals_replay.py`, so the
Python tests hold C++ to the judge (preflight F9). Each set is a record: u64 set, i64 exposure start and end (ns),
5 x u8 status, then every keypoint as 3 x f32 and every sound feature as f32, in table order. With a card's data
file, C++ computes the features itself and the record's are not read. It writes one record a set: the features as f32,
a u8 that is 1 when placed by arrival, and each signal's u8 state, u8 why and u16 changes. With `--steps` it also
writes the page's messages (`page-message.md`), one a line, and `--lab` gives each set's middle in lab time (i64 ns, 0
unknown). `--every` is how often each slot is due, and `--heads` has each set's head (the 104 bytes of a pulse record from
`head_state` on). With `--head` the head fit (`head-fit.md`) finds each set's head from its keypoints, by `--calibration` (and
`--rig`, its rig's cameras) and `--shape`, and writes it to that file as the same 104 bytes; the signals read that head. With
`--states` those messages carry the states (`states.md`), judged against the usual in `--usual`; with `--day` as well,
that file is saved with the session added. The records are the same bytes with and without them.
