# Backlog — wl-xcamacq

What is open, one line each: `- **XA-NNN** <title> — <date>, <link> — waits on: <what, or nothing>`.
Closing one removes its line in the commit that does the work.

**Next free ID: XA-004.**

## Waiting on another repository
- **XA-001** Ask wl-xtasks for a block of event codes for the named signals; each code is assigned as a signal is added and shown to the PI (the PI, 2026-12-19). — 2026-12-19, [decisions.md](decisions.md) — waits on: wl-xtasks' answer ([asks/wl-xtasks.md](asks/wl-xtasks.md))
- **XA-003** Run `tools/export_onnx.py` on a trained DeepLabCut 3 model and compare with DeepLabCut's keypoints: it has run once, on an untrained ResNet-50 from DeepLabCut's default config, where the two agreed within 0.014 px (the plan's Task 4). — 2026-12-19, [model-folder.md](contracts/model-folder.md) — waits on: wl-xeval's first trained model ([asks/wl-xeval.md](asks/wl-xeval.md))
