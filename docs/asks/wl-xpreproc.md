# What wl-xspectator asks of wl-xsavefile

(Called wl-xpreproc until 2026-12-24. This file keeps its name, since dated documents point to it.)

Nothing here is done in wl-xsavefile by us. Each part names what it rests on in the design
(`docs/superpowers/specs/2026-12-16-wl-xcamacq-design.md`). Later tasks of the plan add their parts to this file; what
wl-xsavefile answers comes back here. Nothing in wl-xsavefile was opened to write it: its names below are the design's.

## 1. What the design changes for you (the design's §3.3 and §5)

**The behavior sidecar needs an amendment.** The design follows wl-xsavefile's `behavior_camera_sidecar.json`, with
three changes:
- **`trigger_source` becomes `eyebox`**, where it now says `syncbox`. The eye box makes the behavior cameras' trigger
  in its own hardware, from its own pulses (every 10th at 1000/s, every 5th at 500/s), and keeps it running through an
  eye-tracker restart (§3.3).
- **The cameras no longer free-run.** One line triggers all five, so their frames are taken together.
- **The set number and each camera's trigger count are recorded** for every frame, beside its frame number, its own
  timestamp and the barcode line's state read on that frame. The barcode places each frame on lab time, as it does
  the eye tracker's frames (§3.3: there is no link from the eye box to this PC, so no eye-box pulse count is
  recorded).

**The folder's name: `xspectator/`** in the session's folder, for this system's files (§5). Is that name acceptable, and
does it count as an acquisition system of its own there, needing its own `DONE` marker?

**Where a signal's onset sits in time.** Each named signal's onset and end are strobed as event codes by wl-xcon when
the message arrives, which is after the frame. The exact frame time is in this system's own file under the same onset
number (§5). **Do you want the delay in the code stream instead (an escape), or will you read the frame times from our
file?**

## 2. What wl-xsavefile answered, 2026-12-24

From its session, not yet from its own documents; what it says was decided there is its report.

- **No sidecar.** It proposes that we do not write `behavior_camera_sidecar.json` at all: `live.json` says everything it
  held. This replaces §1's amendment. We agree.
- **The original video is kept forever on tape**; the smaller re-encode stays on the storage server for viewing. The
  original leaves the storage server only when its tape copy is verified and offline pose has run.

What it asks of our files (the plan's Task 9), all agreed:
1. The draft contracts and a golden session, at version 0, **before version 1 is frozen**. We say when that is near.
2. For each frame: the barcode line's state, the camera's own timestamp and frame number, and the computer's arrival
   time, each naming its clock. If a camera cannot report the line's state with each image, we ask before choosing
   another way.
3. For each video file: first and last frame, start and end on the computer's wall clock with that clock's state, and a
   checksum.
4. Two markers, never edited: `DONE`, once a session is copied and checked, and one once offline pose has finished.
   Open: the second one's name, and who writes it, since offline pose does not run in this program.
5. Each onset's number in `signals.jsonl` matches the strobed code it belongs to. wl-xcon strobes, so this needs its
   side too.
6. A row that says who did something has `by`, with a `kind` (member, box or system) and a name. **No name in a
   free-text sentence.**

**The size it plans with: 0.09 TB an hour** was for four cameras, at the design's ASSUMED 50 Mb/s a camera (§3.5). There
are now five (part 3): at the same ASSUMED rate, 0.11 TB an hour. It is told again when the picture size and the bitrate are decided.

## 3. The signals message is version 2 (2026-12-24)

What our files say of a set follows [the signals message](../contracts/signals-message.md), now **version 2; version 1 is
withdrawn**, before any file was written by it. New in it, and so to expect in our files:
- **Five cameras,** slots 0 to 4; slot 4 is the front face camera, with a video of its own.
- **Two camera statuses:** 5 *not due* (no picture was meant to be taken in that set: not a lost frame) and 6 *blocked*
  (something of the rig stands in its view); and two reasons for "not measured": 10 *blocked*, 11 *too rough*.
- **The head's place and angles** a set (`head_mm`, `head_deg`), each with its total error (`head_mm_error`, `head_deg_error`),
  the part of it that heads on other points need not share (`head_mm_fit`, `head_deg_fit`), and the part of that that is new in each set (`head_mm_noise`, `head_deg_noise`),
  its state and reason (`head_state`, `head_why`), whether its shape is provisional (`head_flags`), and what it was judged
  from (`head_cameras`, `head_used`, `head_left_out`). Not measured is NaN with its reason, never a zero. The table names the
  head shape and the calibration (`head`: `shape`, `calibration`). Without either it always says not measured.

## 4. Heartbeats and breaths: `body.bin` (2026-12-26)

One more file from this system, for a session with a pulse clip, a breath probe or both. Built and tested in simulation; no program writes
it in a session yet. Its bytes: [the contract](../contracts/body-message.md), "The session's file", with golden files in
`tests/golden/body-v1/` and a reader in Python, `wl_xspectator.bodymsg.read`. It is version 1, and no file of it exists yet: say now if it must differ.
- **What is in it:** a header naming each sensor, its channel of the acquisition card, its sensor's file with its SHA-256, and every setting it
  was found with; then 80 bytes for each heartbeat, each start of a breath in and out, and each change of why nothing is measured.
- **Where:** in a folder of this system's part of the session, `xspectator/body/` is our proposal. **Is that name acceptable?**
- **A second finding never goes over the first.** One made later from the card's samples goes into a folder of its own.
- **A finder made anew within a session** (other settings, or another sensor's file) has a new `run` number, and one file holds one run of each
  sensor. So it needs a new folder too: **one session may have several, to be read in the order of their times.** Say how they are to be numbered.
- **A cut file** is read up to its last whole message and says so. One that ends between two messages cannot be told from a whole one, so we ask that
  the closed file has a checksum, as each video has (part 2, item 3).
- **Lab time** is in each message, 0 while it is not known. The program's own clock is always there, so such messages can be placed afterwards.
- The sensors' files themselves belong with the session: the header has only their names and SHA-256.
