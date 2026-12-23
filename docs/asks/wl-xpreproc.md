# What wl-xspectator asks of wl-xpreproc

Nothing here is done in wl-xpreproc by us. Each part names what it rests on in the design
(`docs/superpowers/specs/2026-12-16-wl-xcamacq-design.md`). Later tasks of the plan add their parts to this file; what
wl-xpreproc answers comes back here. Nothing in wl-xpreproc was opened to write it: its names below are the design's.

## 1. What the design changes for you (the design's §3.3 and §5)

**The behavior sidecar needs an amendment.** The design follows wl-xpreproc's `behavior_camera_sidecar.json`, with
three changes:
- **`trigger_source` becomes `eyebox`**, where it now says `syncbox`. The eye box makes the behavior cameras' trigger
  in its own hardware, from its own pulses (every 10th at 1000/s, every 5th at 500/s), and keeps it running through an
  eye-tracker restart (§3.3).
- **The cameras no longer free-run.** One line triggers all four, so their frames are taken together.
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
