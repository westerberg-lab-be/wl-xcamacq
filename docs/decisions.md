# Decisions

What the PI decided for wl-xspectator (named wl-xcamacq until 2026-12-23), with the date and how it was
asked. The eye tracker, wl-xeyes in the entries up to 2026-12-24, is now wl-xgaze. Quoted words are his choices in the question dialog. A later decision overrides an earlier one. The
design (`docs/superpowers/specs/2026-12-16-wl-xcamacq-design.md`) holds the reasoning.

| Date | Decision | Asked as |
|---|---|---|
| 2026-12-16 | Share wl-xeyes' lower layer as a library; live pose by DeepLabCut models exported to TensorRT | "Share wl-xeyes' code" |
| 2026-12-19 | The behavior lamps are switched by the eye box with the session, inside wl-xeyes' welfare item 2, each with its share of one infrared budget | "Yes, under the eye lamp's rules" |
| 2026-12-19 | "Not drinking" only warns and is not welfare-listed | "No, ordinary code" |
| 2026-12-19 | The first shared starting model builds on a public pretrained model, cited in the lab's reference library; each animal's own labels refine it | "Start from a public model" |
| 2026-12-19 | This repository is public, Apache-2.0 | "Public, Apache-2.0" |
| 2026-12-19 | Ask wl-xtasks for a block of event codes for the named signals; each assignment is seen by the PI | "Yes, reserve a block" |
| 2026-12-19 | The list of named signals is settled with the PI when the first task needs one | "Settle with the first task" |
| 2026-12-19 | The eye cameras are a Blackfly S pair at 500 images a second (a faster pair's cost and fans ruled it out), so the behavior cameras follow Teledyne FLIR (design §3.1); how they reach the PC over fiber is being looked into | "Choose Blackfly now", in wl-xeyes' choice |
| 2026-12-19 | The build plan is approved, including cutting the shared layer (`xcore`) out of wl-xeyes; the eye tracker's restart program moves unchanged and stays its welfare item 1 | "Approve, split too" |
| 2026-12-19 | The split waits until wl-xeyes' restart fix (XY-076) is reviewed and merged, so the code moves once | "Wait for XY-076" |
| 2026-12-19 | Pose and encoding are timed first on a lab workstation with an NVIDIA RTX 40-series card (the model as the PI named it, confirmed on the machine before the record is written); indicative only, repeated on rig 1's camera PC | Named in the dialog |
| 2026-12-19 | NVIDIA's closed libraries (CUDA, TensorRT, the video encoder) for the GPU build, off by default; DeepLabCut in the offline export tool, once its license is read and recorded | "Allow both" |
| 2026-12-23 | **Tentative, nothing ordered:** four Basler a2A2464-115g5mBAS a rig, on the network. This replaces "the behavior cameras follow Teledyne FLIR" (2026-12-19) | "the network one for bhv" |
| 2026-12-23 | The code that calls the camera maker's library (pylon) stays in a private lab repository; this one keeps only the way in | "Keep that part private" |
| 2026-12-24 | The plan for the way in and the pylon part is approved: a named socket for camera back ends in the public camera interface, built after `xcore`; one pylon part for the behavior and arcade cameras | "Approve" |
| 2026-12-24 | The eye cameras' part, which calls the maker's other library, is private too; both live in one private repository, `wl-xpylon` | "Yes, private too"; "Yes, wl-xpylon" |
| 2026-12-24 | WELFARE, as a design: the behavior lamps have two modes, flash with the exposure (the default) and steady. Steady adds at most 16 W/m² at the eyes, 86 with the eye lamp (computed); the electronics hold a limit in each mode. The measured light still needs his approval before any animal | "switch between flash triggered and steady", default flash; "Brighter steady light" |
| 2026-12-24 | The body cameras have two settings: upright 1200 x 1920 at 100/s, or the full frame at 50/s | "switch option between 100 fps upright and 60 fps full frame"; then "50 a second" |
| 2026-12-24 | The lamp choice is on hold until the camera maker answers whether its bar lamps come at 940 nm | "on hold till we hear back" |
| 2026-12-24 | The behavior page serves one person at the rig and all four uses: tasks that react, movement data, the animal's state, a record to look back at | "One person at the rig" |
| 2026-12-24 | The page is timeline first, with compact rows and a confidence line in each row | "b, but with more compact timelines"; "B1: in each row" |
| 2026-12-24 | States are shown by color, without a bar or a sound; two at once are striped like a barber pole; drowsy is violet with a white outline; a state that cannot be judged is dashed amber | "with color indicating state"; "like a barber pole"; "Violet, white outline"; "Dashed amber" |
| 2026-12-24 | Restless is judged against both the animal's recent sessions and the start of today | "Both" |
| 2026-12-24 | Unsure points are hollow, and a signal turns "not measured" on the page only after a setting; the files keep every gap | "1, and i want confidence measures plotted" |
| 2026-12-24 | A click on the timeline shows the pictures of that moment, for the last minutes only | "Yes, the last minutes" |
| 2026-12-24 | Drowsy is judged from the face cameras, helped by the eye tracker. The states are split: this program judges what its cameras see, wl-xcon adds rewards and the eye tracker and shows one combined state | "Face cameras, eye tracker helps"; "Split between them" |
| 2026-12-24 | Restless: outside the animal's own normal range for 1 minute (a starting value), by movement or by shaking, either is enough | "Outside its normal range"; "1 minute"; "Either is enough" |
| 2026-12-24 | The behavior page's design is approved, with the choices marked [call] in it | "Approve" |
| 2026-12-24 | The behavior page's plan is approved for its Tasks 1 to 5, which need no hardware | "Yes, build steps 1 to 5" |
| 2026-12-24 | Restless is judged on the middle value (median) of the last minute, not on every second of it | "Yes, the minute's middle value" |

## Approval
The design was approved on 2026-12-19: "Approve, write the plan". That covers creating this public
repository and writing the build plan. It orders nothing: cameras follow the eye-camera maker, and the
PI chooses and buys.

