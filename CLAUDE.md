# Working conventions — wl-xspectator

These conventions bind every session (human- or AI-driven) working in this repository. They are
wl-xgaze's (its `CLAUDE.md`), as they apply to behavior cameras.

## When you change what this package needs, or where it runs

Update `wl.yaml` in this repository, then run:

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

## Before you write a claim about another repository

Open that repository's own documents and read the passage you are relying on.

Every falsehood found while building the registry came from not doing this: a
status copied from a checkpoint that had gone stale, three tool dependencies
read out of a paragraph describing the manual process a tool replaces, a
quotation that appears in no source. A green test suite caught none of them.

## What the lab already learned

Other sessions have paid for lessons and built tools you may be about to rebuild.
**Before starting work in a domain**, run `wlo learn <topic>` (`wlo learn` alone
lists the topics) and read what it points to. How to get `wlo` is in the
paragraph below.

**When you pay for a lesson**, write it in this repository's learnings file, in
the same commit, and declare the file under `learnings:` in `wl.yaml`.
**When you copy a tool from another repository**, declare it under `tools:` with
`forked_from`, at the full sha you copied. **When you carry a fix into a fork, or
decide not to**, move `forked_from.commit` to the commit you reconciled with.
**When you fix a tool here**, `wlo forks` compares against `origin/main`, so it
shows nothing until the fix is there. Once the fix is on `origin/main`, run
`wlo forks --of <this slug>`; every fork listed under the tool you fixed needs
the fix carried, or a decision recorded by moving its `forked_from.commit`.

For anything beyond this repository — what a package is called elsewhere, what
a machine class needs, which `wl-*` names resolve to nothing — use a
`wl-orchestrator` checkout (`pip install -e ".[dev]"`, editable matters):

    wlo show <slug>     what a package is, and what it is called elsewhere
    wlo stack dws       what a workstation needs, and why
    wlo host <name>     what one machine needs, from wl-stack's hosts.yaml
    wlo reconcile       wl-* names in the lab's docs that resolve to nothing
    wlo check .         this repository's manifest, from an orchestrator checkout
    wlo dependents <s>  who breaks if <s> changes what it publishes
    wlo learn [topic]   what the lab already learned about a topic
    wlo forks [--of s]  copies of a tool that are behind their original

Its `docs/known-gaps.md` records what is known broken; `docs/superpowers/specs/`
holds the design and the reasoning.

## Read order before touching code
1. `docs/CHECKPOINT.md` — where the build is, what is next, and what to read. Believe it.
2. `docs/backlog.md` — what is open, one line each.
3. The design, `docs/superpowers/specs/2026-12-16-wl-xcamacq-design.md`, and the plan it names (the
   plan's header, then your task).
4. `docs/decisions.md` — what the PI decided.

## The shared layer is wl-xgaze's
- The lower layer (cameras, timing, recording, the console's link) is wl-xgaze's, used as a library and
  changed only there, through its own review. Formats it defines stay byte-identical here.
- **wl-xgaze keeps a clean room** (its `CLEANROOM.md`). Whoever changes the shared layer keeps it too:
  never open, fetch, search or quote OpenIris or OpenIrisDPI material.

## No camera is ordered
- Agents never order. The PI's choice is **tentative** (2026-12-23): Basler a2A2464-115g5mBAS, four a rig, on the
  network. The code that calls the maker's library stays in a private lab repository, never here (the PI, 2026-12-23).
- **No number that belongs to a camera appears in the code or its defaults.** It comes from the
  camera's file. Every camera sits behind wl-xgaze's one `camera` interface.

## Welfare
- **The behavior lamps are wl-xgaze's welfare item 2** (the PI, 2026-12-19): the eye box switches them
  with the session, each with its share of one infrared budget. Code that touches them lives in
  wl-xgaze and goes to the PI as built before any animal. Nothing here may switch or raise a lamp.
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
