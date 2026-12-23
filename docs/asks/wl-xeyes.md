# What wl-xspectator asks of wl-xeyes

Nothing here is done in wl-xeyes by us. Each part names what it rests on in the design
(`docs/superpowers/specs/2026-12-16-wl-xcamacq-design.md`). The two parts of the plan that change wl-xeyes (Tasks 1 and
10) are made on wl-xeyes branches, under its own review, welfare items and clean room, and only on the PI's yes.

## 1. `xcore`, the shared layer (the design's §4.1; the plan's Tasks 1 and 10)

The camera, clock, disk-space, restart and console-link code cut out of wl-xeyes into a library, `xcore`, inside
wl-xeyes, unchanged, with wl-xeyes' own suite green and untouched. Wave 1 (Task 1) moves what needs no change of
behavior; wave 2 (Task 10) generalizes the copy after a session. This repository takes `xcore` by CMake `FetchContent`
at a full commit on wl-xeyes `main`. The PI's decisions of 2026-12-19: the split is approved, the restart program
moves unchanged and stays wl-xeyes' welfare item 1, and the split waits until XY-076 is reviewed and merged.

## 2. The eye box's four behavior triggers (the design's §3.3)

The eye box makes the behavior cameras' trigger in its own hardware, on **four more outputs**, inside the booth:
- **every 10th of its pulses at 1000/s, and every 5th at 500/s**, so the behavior cameras stay at 100/s whatever
  speed the eyes are tracked at;
- **running through a tracker restart**, so this system keeps recording while the eye tracker starts again;
- trigger levels to each camera's input through the box, as for the eye cameras (wl-xeyes design §3.3, item 2).

## 3. Both lamp sets, inside welfare item 2 (the design's §3.2)

The PI decided on 2026-12-19 that the behavior lamps (940 nm) are switched by the eye box with the session, inside
wl-xeyes' welfare item 2, under the eye lamp's rules:
- **both lamp sets switched with the session**, on only while a session runs;
- **one infrared budget for both**, measured at the eye with everything on, each lamp sealed at its share of it.

**Nothing here drives a lamp.** wl-xspectator only reads, from its own images' brightness, whether its lamps look right,
and warns when they do not.
