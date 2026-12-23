# Backlog — wl-xspectator

What is open, one line each: `- **XA-NNN** <title> — <date>, <link> — waits on: <what, or nothing>`.
Closing one removes its line in the commit that does the work.

**Next free ID: XA-003.**

## Waiting on another repository
- **XA-001** Ask wl-xtasks for a block of event codes for the named signals; each code is assigned as a signal is added and shown to the PI (the PI, 2026-12-19). — 2026-12-19, [decisions.md](decisions.md) — waits on: the plan's task that sends the first signal
- **XA-002** Tell wl-xeyes and wl-xpreproc what this design changes for them: the eye box triggers the behavior cameras and switches their lamps, and the video sidecar names `trigger_source` eyebox (design §3.2, §3.3, §5). — 2026-12-19, [the design](superpowers/specs/2026-12-16-wl-xcamacq-design.md) — waits on: nothing
