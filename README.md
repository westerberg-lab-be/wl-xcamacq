# wl-xspectator

Named `wl-xcamacq` until 2026-12-23.

The lab's behavior-sensing system for its experiment rigs. On the rig's camera PC it runs the behavior
cameras, tracks body parts (face, hands, mouth) live with trained pose models on the GPU, turns them into
named signals (for example, a hand on the touch bar or the mouth at the spout) and sends those to the
experiment controller, wl-xcon. It records the video and the measurements for offline analysis.

It shares the lower layer of wl-xeyes, the lab's eye tracker, as a library: cameras, timing, recording
and the console's link.

**Status:** design approved 2026-12-19; the build has begun: the message to wl-xcon is fixed byte by byte
(`docs/contracts/signals-message.md`), and pose runs behind one interface on the CPU and from a simulation's truth
(`docs/contracts/model-folder.md`), and through TensorRT on an NVIDIA GPU in a build with `-DXSPECTATOR_GPU=ON` (compiled,
not yet run on a GPU); a simulated rig draws four cameras' frames (`docs/contracts/frame-record.md`)
with the truth beside them (`docs/contracts/truth.md`); named signals and sound features are judged in simulation,
each "not measured" with its reason (`docs/contracts/signals.md`); nothing runs a camera yet. Where the build is lives in
`docs/CHECKPOINT.md`. The design is `docs/superpowers/specs/2026-12-16-wl-xcamacq-design.md`.

License: Apache-2.0 (`LICENSE`).
