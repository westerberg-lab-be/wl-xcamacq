# The signals message (version 1)

What wl-xspectator sends wl-xcon for every set of the behavior cameras: each camera's keypoints, each pair's 3D points,
each named signal's state with its reason when it is not measured, and the sound features, with the time of the
exposure on the rig's clock and on lab time (the design's §5).

- **Who owns it:** this repository, until wl-xcon adopts it (`docs/asks/wl-xcon.md`); wl-xcon then owns it and a
  change is made there first.
- **Its readings:** Python `wl_xspectator/message.py` (the reference, with `Reader`, which decides which records a
  reader gives and what it counts) and C++ `include/xspectator/message.hpp`. Both are held to the golden files in
  `tests/golden/message-v1/`, which `tools/make_golden.py` writes and `--check` compares.
- **The tables below are read by `tests/test_message.py`**, which checks that each field sits at its offset and
  that changing it changes only its own bytes. The `Field` column names the field in both languages.
- **Every name and number in the golden files is a fixture.** No list of signals ships (the plan's Call 14).

## Transport

One message is one UDP datagram on the direct link to wl-xcon, **little-endian**, **at most 8192 bytes**. There are
two kinds: a **table**, which names what the rows hold, and **pulses**, which carry one or two records laid out by a
table.

- A table is sent when the program opens, at every change (a new model, a changed list of signals), and once a
  second. The program sends a new table **before** any record laid out by it.
- Each pulses message carries the newest record and the one before it, **newest first**, so one lost message costs
  nothing.
- **Pulses are read only by the table whose id they carry.** A reader that does not hold that table counts their
  records and gives none of them; it never reads them by another table.

## The header

Every message starts with these 32 bytes.

| Offset | Field | Type | Meaning |
|---|---|---|---|
| 0 | `magic` | 4 bytes | `XSSG` |
| 4 | `version` | u16 | format version, 1 |
| 6 | `kind` | u8 | 1 table, 2 pulses |
| 7 | `records` | u8 | 0 in a table; 1 or 2 in pulses, newest first |
| 8 | `run` | u32 | drawn at random when the program starts; a new one is a new run |
| 12 | `table_id` | u32 | CRC-32 (zlib's) of the table's JSON bytes, 1 where that CRC is 0; never 0 |
| 16 | `sent_ns` | i64 | time sent, ns, on the rig's clock (with flag bit 0 off: this PC's monotonic clock) |
| 24 | `rate_hz` | u16 | sets per second, as set; 0 not stated |
| 26 | `flags` | u16 | bit 0: the times are on the rig's clock, which is trusted. Other bits 0 |
| 28 | `bytes` | u32 | bytes after the header |

A message is refused when it is shorter than 32 bytes or longer than 8192; the magic or the version is not these;
the kind is not 1 or 2; `records` is not 0 in a table, or not 1 or 2 in pulses; the table id is 0; a flag other than
bit 0 is set; or `bytes` is not the message's length less 32.

## The table

A table message is the header and the table's JSON, **at most 8160 bytes**. In the header, `table_id` is the id of
exactly these bytes, and `records` is 0.

    {"cameras":[{"slot":0,"role":"face_l","model":"fixture@1","keypoints":["eye_l","eye_r",...]}, ... ×4],
     "pairs":[{"name":"face","slots":[0,1],"points":[...]}, ...],
     "signals":["hand_up_l",...],
     "sound":["mic_l_level",...]}

**The canonical form, which the id is taken of and which a reader requires:**
- UTF-8, and in fact ASCII: every character outside ASCII, and every `"` and `\`, is escaped as JSON escapes it; a
  character above U+FFFF as its two UTF-16 halves. Hex digits are lowercase (`é`).
- No whitespace between tokens.
- The keys in the order shown, and no others: `cameras`, `pairs`, `signals`, `sound` at the top; `slot`, `role`,
  `model`, `keypoints` in a camera; `name`, `slots`, `points` in a pair.
- Numbers (only `slot` and `slots`) as plain decimal integers.

This is what Python's `json.dumps(..., ensure_ascii=True, separators=(",", ":"))` writes for keys in that order, and
what nlohmann/json's `dump()` with `ensure_ascii` writes. **A reader takes the CRC of the bytes it received** and
needs to write nothing; it refuses a table whose bytes are not in this form, so that one table has one id.

**What a table may hold:**
- **Four cameras**, slot k at index k. `role` names the camera (`face_l`, ...). `model` is `"<name>@<version>"` from
  the model's folder (`model.json`), or `""` with no model loaded, and then no keypoints. At most **48 keypoints** a
  camera, in the order the model gives them.
- **At most 2 pairs**, each of two different slots, with at most **48 points**. Until a pair is calibrated its points
  are NaN in every record.
- **At most 64 signals** and **32 sound features**.
- **Every name** (a keypoint's, a point's, a signal's, a feature's, a pair's, a role) is **1 to 16 bytes of UTF-8**
  with no control character (U+0000 to U+001F, U+007F), and names nothing twice in its list; roles are four
  different ones. A model is at most 64 bytes.
- **The JSON is at most 8160 bytes.** Names in printable ASCII without `"` or `\` always fit: every limit at once,
  with every name 16 bytes and every model 64, is 7951 bytes (ARITHMETIC, `largest_table.bin`). Escaped names take
  more room, and a table that then passes 8160 bytes is refused by the packer.

## A pulse record

Given the table, a record is 40 bytes, then its parts in table order. Its length is
**`40 + 12ΣK + 12ΣP + 4S + 4F`** (K keypoints a camera, P points a pair, S signals, F sound features), and the
header's `bytes` is `records ×` that. Offsets below are from the record's start; the first record starts at 32.

| Offset | Field | Type | Meaning |
|---|---|---|---|
| 0 | `set` | u64 | the behavior cameras' trigger, counted from the first aligned one (the plan's Call 8) |
| 8 | `mid_rig_ns` | i64 | middle of the exposure, rig's clock, ns |
| 16 | `rig_error_ns` | u32 | its error, ± ns; 4294967295 unknown |
| 20 | `lab_error_ns` | u32 | lab time's error, ± ns; 4294967295 unknown |
| 24 | `mid_lab_ns` | i64 | middle of the exposure, lab time (ns since 1970 UTC); 0 unknown |
| 32 | `skipped` | u16 | sets with no record since the record before (skipped by pose, or lost); stops at 65535 |
| 34 | `flags` | u8 | bit 0: the time is the arrival time; bit 1: sound placed by arrival. Other bits 0 |
| 35 | `present` | u8 | cameras whose frame is in the set: bit k for slot k. Bits 4 to 7 are 0 |
| 36 | `status` | 4 × u8 | each slot's status: 0 measured, 1 no frame, 2 camera lost, 3 lamp wrong, 4 no model |

Then:
- **per camera,** K × (x, y, likelihood) as 3 × f32: full-sensor pixels of that camera, x right, y down, a pixel's
  center at an integer; likelihood 0 to 1. **A slot whose status is not 0 has NaN, NaN, 0** for every keypoint. A
  moved camera only warns (the design's §7), so it has no status of its own.
- **per pair,** P × (x, y, z) as 3 × f32, mm; all three NaN where not calibrated.
- **per signal,** u8 `state` (0 off, 1 on, 2 not measured), u8 `why` (0 none, 1 camera, 2 lamp, 3 model, 4 sound
  input, 5 not calibrated, 6 not set, 7 likelihood), u16 `changes` (onsets plus ends this run, running over at 65536).
  **State 2 if and only if why is not 0:** "not measured" always says why, and on or off never carries a reason.
- **per sound feature,** f32; NaN not measured.

**A record is refused** when a flag or a `present` bit not named above is set; a status is above 4; a slot measured
(0) has no frame present, or one with no frame or lost (1, 2) has one; lab time is 0 while its error is not
4294967295; a slot not measured carries anything but NaN, NaN, 0, or a measured one a keypoint that is not finite with
a likelihood from 0 to 1; a 3D point is neither all finite nor all NaN; a state or a reason is out of range, or they
disagree; a sound feature is infinite. **A message is refused** when its two records are not newest first, or its
`bytes` is not `records ×` the record's length. A packer refuses what a reader would.

## What a reader does (`message.Reader`)

- It learns a table from each table message, by its id, and keeps it.
- It gives each record once, oldest first, and only goes forward: a record not newer than the last it passed, or a
  message of the run before this one, gives nothing.
- A new run number starts it over (`restarts` counts them).
- `lost` counts the sets between the records it gave that it got no record for and that the record after them does
  not count as skipped. One message dropped costs nothing, since the next repeats its record.
- `unknown_table` counts the records of pulses whose table it does not hold, once each. They are never given, even
  after their table comes.
- A refused message raises `FormatError` and changes nothing. A table id it does not hold is `UnknownTable`, a kind
  of `FormatError`, from `unpack`.

## Sizes (ARITHMETIC)

`largest.bin`, every limit at once, two records: 32 + 2 × (40 + 12 × 192 + 12 × 96 + 4 × 64 + 4 × 32) = 32 + 2 ×
3880 = **7792 bytes**. Its table message is 7983 bytes. The example table's pulses (4 × 12 keypoints, no points, 8
signals, 6 features) are 704 bytes with one record and 1376 with two.

## The golden files (`tests/golden/message-v1/`)

| File | What |
|---|---|
| `table_example.bin` | 4 cameras × 12 keypoints, 2 pairs × 0 points, 8 signals, 6 features |
| `table_escapes.bin` | names JSON must escape: a quote, a backslash, two-, three- and four-byte UTF-8; a camera with no model |
| `table_crc_zero.bin` | a table whose CRC-32 is 0, so its id is 1 |
| `largest_table.bin` | every limit at once |
| `one_set.bin` | one record, everything measured and known |
| `two_sets.bin` | two records |
| `camera_lost.bin` | slot 2 lost: its keypoints NaN, NaN, 0, the signals that need it not measured for the camera |
| `each_why.bin` | one signal for each reason, and a slot with each status but "lost"; a sound feature not measured |
| `clock_unknown.bin` | the rig's clock not trusted, the errors and lab time unknown, times by arrival |
| `skipped_saturated.bin` | `skipped` at 65535 |
| `largest.bin` | every limit at once, under `largest_table.bin`: 7792 bytes |
