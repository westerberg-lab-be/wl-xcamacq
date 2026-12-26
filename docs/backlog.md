# Backlog — wl-xspectator

What is open, one line each: `- **XA-NNN** <title> — <date>, <link> — waits on: <what, or nothing>`.
Closing one removes its line in the commit that does the work.


## Waiting on another repository
- **XA-001** Ask wl-xtasks for a block of event codes for the named signals; each code is assigned as a signal is added and shown to the PI (the PI, 2026-12-19). — 2026-12-19, [decisions.md](decisions.md) — waits on: wl-xtasks' answer ([asks/wl-xtasks.md](asks/wl-xtasks.md))
- **XA-003** Run `tools/export_onnx.py` on a trained DeepLabCut 3 model and compare with DeepLabCut's keypoints: it has run once, on an untrained ResNet-50 from DeepLabCut's default config, where the two agreed within 0.014 px (the plan's Task 4). — 2026-12-19, [model-folder.md](contracts/model-folder.md) — waits on: wl-xgameover's first trained model ([asks/wl-xgameover.md](asks/wl-xgameover.md))
- **XA-007** Build the pylon part, on simulated cameras first, in the private repository `wl-xpylon` (its `docs/way-in.md`). — 2026-12-24, [decisions.md](decisions.md) — waits on: wl-xgaze's XY-095, then `xcore` (the plan's Task 1), then the way in

## Waiting on a machine
- **XA-004** Time pose again on rig 1's RTX 5070 Ti before the cameras are ordered (design §9), with `tools/measure_pose.py`, and look first that its card has all 16 PCIe lanes. On a lab RTX 4080 SUPER (4 lanes), 2026-12-24, four cameras at 100/s fit only at 640 x 400 with a ResNet-50 in FP16. — 2026-12-24, [the record](measurements/linux-nvidia/2026-12-24-pose-summary.md) — waits on: rig 1
- **XA-005** Find each keypoint's peak on the GPU instead of copying the heatmaps back: XA-004's record shows the copy and the CPU's peak finding take 23.5 of an HRNet-w32's 29.3 ms at 640 x 416, on 4 PCIe lanes. Needed for any HRNet at 100/s. — 2026-12-24, [the record](measurements/linux-nvidia/2026-12-24-pose-summary.md) — waits on: an NVIDIA machine to test it on

## Waiting on nothing
- **XA-011** Build the behavior page's part here, by its plan; the design is approved. — 2026-12-24, [the design](superpowers/specs/2026-12-24-behavior-page-design.md) — building by [the plan](superpowers/plans/2026-12-24-behavior-page.md) — waits on: nothing for Tasks 1 to 5; Task 6 on the build plan's Tasks 1, 8 and 12
- **XA-015** The page's last step is never sent when the pictures end: `Steps` closes a step only when the next one begins, so the last 50 ms before a stop are missing. — 2026-12-24, [page-message.md](contracts/page-message.md) — waits on: nothing
- **XA-016** A set number or a step number that jumps back or far ahead: say what the signals, the steps and the page do then, and test it. Today one step from far ahead moves the page's present. — 2026-12-24, [page-message.md](contracts/page-message.md) — waits on: nothing
- **XA-017** Read the licenses still marked UNVERIFIED for the page: Pillow's Linux wheel, and Chromium as Playwright downloads it. — 2026-12-24, [dependencies.md](dependencies.md) — waits on: nothing
- **XA-020** Design heart rate and breathing: the face skin's brightness saved live with each picture, before compression, and the chest's movement. Untested at 940 nm, in flash light, and through our video's compression; heart rate was read from infrared video of awake macaques in doi 10.1038/s41598-020-74954-5. — 2026-12-25, [decisions.md](decisions.md) — waits on: nothing
- **XA-021** Look into a radar for heart rate and breathing (macaques: doi 10.1038/s41598-024-63994-w): first whether a radio transmitter in the booth disturbs the neural recordings. — 2026-12-25, [decisions.md](decisions.md) — waits on: nothing
- **XA-022** Add the points and signals for scratching, grooming, repeated movements and facial expressions (ears, brow, nostrils, lips, jaw and tongue; the throat for swallowing), movement in every image and a drowsiness score, before the first pictures are labeled in wl-xgameover. — 2026-12-25, [decisions.md](decisions.md) — first only eyes, nose, mouth, ears and hands (the PI, 2026-12-26) — waits on: nothing
- **XA-026** Measure how long the head fit takes a set, its worst sets too: up to 129 starts of up to `rounds_most` rounds over up to 108 points are allowed, and whether that fits in 10 ms is not known. Then choose `rounds_most`. — 2026-12-25, [head-fit.md](contracts/head-fit.md) — waits on: nothing; the number that counts is rig 1's
- **XA-027** Find each heartbeat and breath in C++, on simulated signals first: the clip's delay undone, the time of each on the lab clock, "not measured" with its reason, a prediction of the next and its error. — 2026-12-25, [the plan](superpowers/specs/2026-12-25-sensor-suite-design.md) — [build plan](superpowers/plans/2026-12-25-beats-and-breaths.md) — waits on: head tracking on `main`
- **XA-030** Count the eye points' errors once in the head's place: with a scan's shape they are in the fit's error and again in `zero_error_mm`, so the place's total is too large (never too small). It needs the shape file to say which points its origin comes from. — 2026-12-25, [head-fit.md](contracts/head-fit.md)
- **XA-029** Design the juice spout, its holder and the breath probe's mount as one piece in stainless steel, everything within the animal's reach included; how the steel is kept electrically apart, or tied, is settled with wl-xreward and wl-sync first. Then to the PI. WELFARE. — 2026-12-25, [the plan's §5](superpowers/specs/2026-12-25-sensor-suite-design.md) — waits on: wl-xreward's answer on steel, and the PI's on insulated or tied to one point (wl-sync's rules do not cover metal at the animal; nothing of the spout may touch its box; the juice itself conducts; first ask the recording system's maker and the lab's safety and veterinary people); the PI's photos with a ruler or a 3D scan of chair and juice tube, January 2027

- **XA-032** Say on the behavior page whether a free head is still: the page message does not say which of its signals is the `head_still` one, nor for how long it has been on, so the head's panel says "not known". — 2026-12-26, [page-message.md](contracts/page-message.md) — waits on: a choice of where it is said, the message's table or the page program's config

**Next free ID: XA-033.**

## Waiting on the PI
- **XA-013** Build head tracking without a head post, in simulation. — 2026-12-24, [the design](superpowers/specs/2026-12-24-head-tracking-design.md) — building by [the plan](superpowers/plans/2026-12-24-head-tracking.md), Tasks 1 to 9 built — waits on: the PI's yes to a sketch, for Task 10
- **XA-006** The design's changes for the Basler cameras: the PI's review of the rest; the lamps' modes and the body views were decided on 2026-12-24. — 2026-12-24, [the draft](superpowers/specs/2026-12-24-basler-changes.md) — waits on: the PI

## Waiting on hardware
- **XA-028** Run the bench tests of the new sensors and write a record of each. — 2026-12-25, [the tests](superpowers/specs/2026-12-25-sensor-bench-tests.md) — waits on: the parts on the lab's order list, which the PI orders
- **XA-008** Four cameras through the booth's switch for four hours with no picture lost, before a second rig's switches are bought. — 2026-12-24, [the draft's §3](superpowers/specs/2026-12-24-basler-changes.md) — waits on: the cameras and one switch
- **XA-009** Design the behavior lamps' limits in the electronics: 15 % on-time at the flash current, a lower current in steady, and no single fault that gives steady light at the flash current. A condition of the choice of lamp: with its flash line on for 1.40 ms in every 8.0 (17.5 %, the worst the eye box's circuit lets through), the lamp holds its light to 15 % or goes dark, does not overheat, and recovers or stays dark in a stated way, shown by the maker's document or our measurement. Then, for wl-xgaze: the nearest place the eyes can reach and the light there. WELFARE. — 2026-12-24, [the draft's §5](superpowers/specs/2026-12-24-basler-changes.md) — waits on: the choice of lamp, on hold since 2026-12-24 until the camera maker says whether it can supply a bar light at 940 nm (its listed ones are 850 nm, the eye lamp's band); then the PI sees the design

