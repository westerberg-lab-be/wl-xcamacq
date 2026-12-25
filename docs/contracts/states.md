# States and the animal's usual (version 1)

Whether the animal is drowsy, restless or looking away, judged beside the camera program's path from image to signal, from what
that path has already made (the page's design, `docs/superpowers/specs/2026-12-24-behavior-page-design.md`, §2.1 and §3).
**It only informs a person: no state acts on anything,** and nothing here changes a signal. The states go out in the
page message (`page-message.md`), whose reasons (`why`) are used here.

- **Its readings:** Python `wl_xspectator/statesref.py` (the reference, and the judge) and C++
  `include/xspectator/states.hpp` (what runs). `tests/test_states.py` and
  `tests/test_looking_away.py` require the same states, reasons, factors and usual from both, set by set.
- **Every number comes from the states file.** `tests/fixtures/states/example.toml` is a fixture, and so is
  `head.toml` beside it, with looking away; their numbers are assumed.
- **Time is counted in sets:** a time is `ceil(ms × rate / 1000)` sets, as in `signals.md`. A set whose number is not
  above the last one's is left out. A set that never came counts as a set not measured, why 8, for each camera that was due in
  it.
- **A set a camera is not due in** (status 5) is no information about it: neither measured nor not. **Every share below is
  of the sets that were due**; every time is still counted in all sets. In a set that never came, a camera was due if the rig
  file's `every` for its slot divides the set's number: `States` is given it. The sound is due in every set.

## The states file

TOML; every key is required, and one not listed is refused, by name. Only the table `[looking_away]` may be left out, for a rig
without the head: that state is then not measured, not set (6).

| Table | Key | Meaning |
|---|---|---|
| `[drowsy]` | `ratio` | an eye is below it when its opening is; above 0 |
| | `hold_s` | above 0, at most 3600 |
| | `[[drowsy.lids]]` | one an eye, at least one |
| each lids | `camera` | a camera's role in the table |
| | `upper`, `lower` | two different keypoints of it: the lids |
| | `reference` | two different keypoints of it: the distance the opening is divided by |
| | `floor` | 0 to 1: a likelihood under it is not measured |
| `[restless]` | `hold_s` | the length of a "minute"; above 0, at most 3600 |
| | `k` | above 0: how many spreads above the median the limit is |
| | `spread_least` | above 0: the least spread, as a share of the median |
| | `today_min` | minutes, at least one `hold_s`, at most 1440: how many kept ones make `today` |
| | `sessions` | a whole number, 1 to 1000 |
| | `shaking` | `true` or `false`: whether the sound feature `shaking` is a source; `true` needs it in the table |
| | `[[restless.movement]]` | one a camera, at least one, no camera twice |
| each movement | `name` | the source's name: 1 to 16 bytes, no control character, no two alike, not `shaking` |
| | `camera`, `reference`, `floor` | as above |
| | `keypoints` | one or more different keypoints of it |
| | `window_ms` | above 0, at most 60000. One that does not reach the camera's picture before gives no value (why 8) |
| `[looking_away]` | `hold_s` | above 0, at most 3600 |
| | `facing` | a `facing` signal of the signal file whose `area` holds the whole screen: its four corners, each up to 5 mm further in, which is how well a calibration knows them, and everything between them |
| | `turned` | two `turned` signals of the signal file, one a side |

## Drowsy

- **An eye's opening** is the distance from its upper to its lower lid over its reference distance. It is measured when
  its camera's status is 0 and all four keypoints are finite and not under `floor`, and the reference distance is above
  0; otherwise its why is its camera's (1, 2, 3, or 10 when blocked) or 7.
- **An eye whose camera is not due** stays as the last set its camera was due in had it; before the first, or when that set never
  came, it is not measured, why 8. A set no eye's camera is due in is not judged: the state and all it says stay.
- **A set is closed** when at least one eye is measured and every measured eye is below `ratio`, and **open** when a
  measured eye is not.
- **It begins** at a closed set `hold_s` after the first of a run of closed sets. An open set ends the run, so a blink
  is never drowsy.
- **It ends** at an open set `hold_s` after the first of a run of open sets. Closed sets do not end that run by
  themselves, or an animal that blinks could never stop being drowsy.
- **Either run is dropped** when fewer than half of the sets due since its first are of its kind; the run begins again at
  the next one.
- **A set with no eye measured is "not measured",** with the lowest why of the eyes. The state before it comes back
  with the next measured set, unless no eye was measured for more than `hold_s`: then it is forgotten and starts from
  off.
- `from` names the cameras of the eyes measured now, each once, with no comparison and no factor.
- **`out`** names the cameras with no eye measured now, each once, with the lowest why of its eyes. `usual` is empty.

## Restless

**The sources** are each `[[restless.movement]]`, and `shaking` when it is set. Each is judged apart, against its own
usual.

- **A movement's value in a set:** the median over its keypoints of the distance each moved since the oldest measured
  set of the last `window_ms`, per second, over the reference distance (what the `moving` rule of `signals.md` compares
  with `speed`). It is not measured with its camera's why, with 7 when a keypoint or the reference pair is under
  `floor`, not finite, or the reference distance is 0, and with 8 when no earlier set of the window was measured.
- **Shaking's value:** `exp(dB × 0.11512925464970229)`, which is 10^(dB/20). Not measured (why 4) when the feature is
  not a finite number.
- **Its minute value** is the median of its measured values in the last `hold_s`: judged every set, once the session is
  `hold_s` old and when at least half of those sets that were due, and at least one, are measured.
- **A source is lost** when fewer than half of the due sets of the last `hold_s` (or since the session began, if later)
  are measured, or none is. Its why is the lowest of the others', and 8 when none was due.
- **The limit of a usual** is `median + k × max(MAD, spread_least × median)` of its minute values; the MAD is the
  median distance from the median. A usual whose median is 0 gives no limit and is not used.
- **Restless holds** while any source's minute value is above the limit of either of its usuals, and not otherwise. The
  minute value is the hold: no second one is added. A source that is lost changes nothing while another is above.
- `from` has one entry for each limit passed, in the file's order of sources, shaking last, `sessions` before `today`.
  `factor` is the minute value over that usual's median; `null` at 1e10 or more.

**Not measured**, when no source has both a minute value and a usual:
1. every source lost: the lowest of their whys;
2. otherwise, of the sources that are not lost: 8 if one has a usual (the session is not `hold_s` old yet), else 9
   (learning its usual).

**What the message says beside it** (`page-message.md`):
- **`out`:** every source that is not judged now, in the file's order, shaking last: a lost one with its why; one that is
  measured but has no usual yet with 9; one that has a usual, before the session is `hold_s` old, with 8. So restless is
  not measured exactly when every source is out.
- **`usual`:** `"past"` when a source that is judged has its `sessions` usual, `"today"` when one has its `today`. Where
  one source has both and another only today's, both are named: `out` and `usual` do not say which source has which.
- **`today_from_us`:** of the sources that are judged and have a `today`, the one whose first kept minute is the latest:
  the lab time that minute began. It is told by the minute's first set that knows lab time, less that set's distance
  from the minute's start at the cameras' set rate, in whole µs; `null` when none of its sets knew it.

## Looking away

Whether the head has pointed away from the whole screen for `hold_s`. It is where the head points, **never where the eyes
look**. It is judged from three named signals as they go out (`signals.md`, "The head"), so their holds and `error_most` count
here too.

- **A set is away** when `facing` is off or one of the `turned` is on, and **facing** when `facing` is on and neither `turned`
  is.
- **Else it is not known,** and the state is not measured, with the lowest reason of the signals that are not. A head measured
  too roughly to say where its line meets the screen is one of these, though it is known not to be turned: that is not "facing".
- **It begins** at a set that is away `hold_s` after the first of a run of them. A set that is facing ends the run and **ends
  the state at once**.
- **The run is dropped** when fewer than half of the sets due since its first are away; it begins again at this one. A set is
  due when a face camera is.
- **A gap:** the state comes back with the next known set, unless none was known for more than `hold_s`: then it is forgotten
  and starts from off.
- **A set no face camera is due in** is not judged: the state and all it says stay.
- `from` names the signals that say so now, with no comparison and no factor; **`out`** those not measured now. After a turn
  that hid the face, `from` is the `turned` signal and `facing` is out. `usual` is empty.
- **Without a calibration** its signals are not measured, and so is it, why 5; without `[looking_away]`, why 6, with nothing
  out.

## When a state began

`since_lab_us` is the lab time, in whole µs rounded down, of the set at which the state began to hold; 0 when it is off
or not measured, or when that set's lab time is unknown. The state a step of the page message carries is the one after
the step's last set.

## The usual

A session's **minute values** do not overlap: the first is of the session's first `hold_s`, the next of the next. One
with under half its due sets measured, or none, is not kept. Each source has two usuals:
- **`sessions`:** all its minute values in the last `sessions` sessions. Used only when each of that many sessions has
  values of this source under the same settings.
- **`today`:** the first `today_min` minutes **kept** of this source in this session, whenever they come (the PI,
  2026-12-24): `floor(today_min / hold_s)` minute values. Made when the last of them is kept, and not before the session
  is `today_min` old; then it never changes. Until then the source is judged without it. Each source has its own, so a
  camera that was out at the start gets a later one.

**The file, `usual.json`,** one an animal, is JSON with these keys and no others:

    {"v":1,"animal":"<id>","sessions":[{"day":"2026-12-24","sources":{"body_left":{"settings":"<64 hex digits>","minutes":[0.12, ...]}}}]}

**`animal`** is the caller's id for the animal: 1 to 64 bytes of UTF-8 with no control character. Two rigs' files, or two
animals', can hold the same settings, so the file says whose it is.

Oldest session first. `minutes` are finite and 0 or more; `day` is the caller's, `YYYY-MM-DD`.
- **`load_usual`:** no file is a new animal, with no session. Only the last `sessions` sessions are taken. A file that
  cannot be read, breaks a rule above, or is another animal's, is refused by name; judging then goes on from an empty
  usual.
- **`save_usual`** writes a file beside it and renames it. It refuses to replace a file that `load_usual` would refuse,
  so a broken file stays as it is until a person has looked.
- **`close(day)`** gives the usual with this session added, and the oldest beyond `sessions` dropped. A source with no
  minute value is left out, and a session with none is not added.

**`settings`** is the SHA-256, in lowercase hex, of this text in UTF-8, each line ending in a newline (U+000A). A
number is its IEEE 754 double as 16 lowercase hex digits, highest byte first.

    movement 1                        shaking 1
    hold_s <number>                   hold_s <number>
    camera <role>                     shaking_high_pass_hz <number>   (the signal file's [sound])
    model <the table's model string>  window_ms <number>              (the same)
    keypoint <name>                   (one line a keypoint, in the file's order)
    reference <name>                  (two lines)
    window_ms <number>
    floor <number>

Minutes under another hash do not count: after a new model or other keypoints, old numbers mean something else. **Not
covered:** the cameras' rate and lens, and the accelerometer and its card. After changing one of those, start a new
usual file.

## What it keeps

Everything is set aside at the start; `step` allocates nothing while every source's name has at most 15 bytes. For each
source: the last `hold_s` of values, the keypoints' places over `window_ms`, and the session's minute values, at most
1440 of them (a day of 60 s; or as many as `today_min` holds, if more). Later ones are not kept.

It runs beside the path from image to signal, never on it. No speed is claimed.
