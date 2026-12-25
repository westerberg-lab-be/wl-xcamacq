# What wl-xspectator asks of wl-xtasks

Nothing here is done in wl-xtasks by us. Each part names the contract it rests on; what wl-xtasks answers comes back
here.

## 1. A block of task-event codes for the named signals (XA-001; the design's §5)

**What we ask:** reserve one contiguous block of task-event codes, inside the task events' range 256-4095, for the
named signals of [the signals contract](../contracts/signals.md). wl-xtasks allocates those codes (wl-xsavefile's
`contracts/events.py`, its ADR-0007), so the block is wl-xtasks' to give, and its size is wl-xtasks' and the PI's to
set.

**What each code is for:** a named signal's onset and its end are each strobed as a code (the PI, the design's §5),
so a signal takes two codes: one for "on" and one for "off". "Not measured" is not strobed; it is in the signals
message with its reason.

**How codes are assigned (the PI, 2026-12-19):**
- A code is assigned when a signal is added to a rig's signal file, never in advance, and never reused for another
  signal.
- Each assignment is seen by the PI before a session strobes it.
- The signal file names the signals, `[signal.<name>]`; which code each name takes is recorded where wl-xtasks records
  its allocations, not in this repository.

**What is not asked:** the codes of any particular signal. `tests/fixtures/signals/example.toml` holds sixteen signals
to test the rules on; they are a fixture, not the lab's list, and nothing here assigns them codes.

**Until the answer:** no signal is strobed. The signals message carries every signal's state without codes, and the
plan's later task that strobes them waits on this block.
