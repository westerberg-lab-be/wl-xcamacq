# Working conventions — wl-xcamacq

These conventions bind every session (human- or AI-driven) working in this repository. They are
wl-xeyes' (its `CLAUDE.md`), as they apply to behavior cameras.

## When you change what this package needs, or where it runs

`wl.yaml` at the root of this repository is this package's own declaration to
`wl-orchestrator`. You author it; nobody else does, and nothing generates it yet.

Update it, then run:

    pip install git+https://github.com/westerberg-lab-be/wl-manifest.git && wl-check

`wl-check` reads only this repository's manifest and fails only on this
repository's faults. It never reads another package, and once installed it
never touches the network — the install is the only step that does.

`wl-manifest` is public, so it needs no credential. It is not on PyPI, and that
name is unclaimed, so `pip install wl-manifest` installs something else.

The moments that require an edit:

| You changed | Update |
|---|---|
| a dependency on software the lab does not write | `third_party` |
| a dependency on another `wl-*` package | `requires` |
| where this software is deployed | `runs_on` |
| what a developer needs in order to work on it | `builds_on` |
| the package's stage, or what it is doing now | `lifecycle`, `status` |

`requires` is the only place an edge between two lab packages is written down
where the other package can see it. The dependency itself lives in
`pyproject.toml`, which nothing outside your repository reads.

A pinned version needs a `why`. The constraint is recoverable from the code;
the reason it exists is not, and it is the only part a future reader cannot
reconstruct.

`wlo stack <machine-class>` builds a real workstation from `runs_on`,
`builds_on` and `third_party` across every package, so a wrong line here puts
wrong software on a real machine. One of the eight original manifests declared
tools its own specs said the repository does not use.

## Read order before touching code
1. `docs/CHECKPOINT.md` — where the build is, what is next, and what to read. Believe it.
2. `docs/backlog.md` — what is open, one line each.
3. The design, `docs/superpowers/specs/2026-12-16-wl-xcamacq-design.md`, and the plan it names (the
   plan's header, then your task).
4. `docs/decisions.md` — what the PI decided.

## The shared layer is wl-xeyes'
- The lower layer (cameras, timing, recording, the console's link) is wl-xeyes', used as a library and
  changed only there, through its own review. Formats it defines stay byte-identical here.
- **wl-xeyes keeps a clean room** (its `CLEANROOM.md`). Whoever changes the shared layer keeps it too:
  never open, fetch, search or quote OpenIris or OpenIrisDPI material.

## No camera is chosen
- Nothing is ordered, and agents never order. The cameras follow the eye-camera maker, Teledyne FLIR
  since the PI chose a Blackfly S pair for the eyes (2026-12-19); the model is still the PI's to choose.
- **No number that belongs to a camera appears in the code or its defaults.** It comes from the
  camera's file. Every camera sits behind wl-xeyes' one `camera` interface.

## Welfare
- **The behavior lamps are wl-xeyes' welfare item 2** (the PI, 2026-12-19): the eye box switches them
  with the session, each with its share of one infrared budget. Code that touches them lives in
  wl-xeyes and goes to the PI as built before any animal. Nothing here may switch or raise a lamp.
- "Not drinking" only warns and is not welfare-listed (the PI, 2026-12-19).

## Rules
- **US English** everywhere (code, docs, comments).
- **This repository is public.** No home paths, personal names, e-mail addresses, vendor contacts,
  machine names or private details of the lab in any file.
- **No timing or precision claim without a measurement.** Every speed in the design is a TARGET. A
  number for this system comes from a script in `tools/`, with its record under
  `docs/measurements/`, and says which machine made it. Literature numbers carry their source and date.
- **A signal that is not known is never sent as known.** A named signal that cannot be judged says why.
- **Sim first.** New functionality ships with a test on simulated or recorded video. Nothing merges red.
- **Hot-path discipline.** From image to sent signal: no allocation after start, no file or log
  writing, no lock another thread can hold, no unbounded loop.
- **Prove a test can fail.** Break the code, see the test name the fault, put it back.
- **A safety component ships with its consumer, or its absence fails.** Missing wiring refuses to
  start; it never does nothing quietly. Test the path, not the piece.
- **Dependency policy.** A new dependency needs a one-line reason where it is declared, a
  `third_party` entry in `wl.yaml`, and a line in `docs/dependencies.md` with its license read from
  the project's own files and the date (otherwise UNVERIFIED). A library under a copyleft or closed
  license also needs the PI's yes.
- **No fabrication.** A fact about outside software or hardware is read from the maker's own page
  and cited with a date, or marked UNVERIFIED.
- **Cite the library for science-facing choices** (wl-xcon's `docs/references/library.bib`), the
  pretrained pose model included.
- **Read the neighboring repository's source before specifying against it.** Change nothing there:
  write what we need in `docs/asks/`.
- **Ask, do not file.** A decision that is science-facing, animal-facing or expensive to get wrong
  goes to the PI as a question when it arises. `docs/decisions.md` records the answer.
- **What is open lives in `docs/backlog.md`, one line per item** (`XA-NNN`). Closing one removes its
  line in the commit that does the work ("closes XA-007").
- **Leave the repository resumable.** A session ends by rewriting `docs/CHECKPOINT.md` in place, one
  page.
- **The lab's colors, by hex, never by word.** Navy `#030711`, magenta `#C9187B` (one accent per
  surface), teal `#12A5A1` (`#0A6E6B` on paper), paper `#FAF8F3`, ink `#16202E`, quiet gray `#55606F`
  (captions), hairline `#8894A6` (rules only).
- **Polished visuals only** (the PI): no overlapping or clipped text anywhere shown.

## Branches and commits
The design and the plan are on `main`. Later work builds on a branch, and `main` moves only on the
PI's merge, by name, after review and a clean full check. Imperative subject line; the body explains
why when it is not obvious. The history is part of the lab record.
