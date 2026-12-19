# Decisions

What the PI decided for wl-xcamacq, with the date and how it was asked. Quoted words are his choices in
the question dialog. A later decision overrides an earlier one. The design
(`docs/superpowers/specs/2026-12-16-wl-xcamacq-design.md`) holds the reasoning.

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

## Approval
The design was approved on 2026-12-19: "Approve, write the plan". That covers creating this public
repository and writing the build plan. It orders nothing: cameras follow the eye-camera maker, and the
PI chooses and buys.

