# Pose time: linux-nvidia, 2026-12-24

Written by `tools/measure_pose.py` (the plan's Task 5). Four frames of the camera's size as one batch, timed from frames in memory to keypoints, by `xspectator-measure pose`.

- Machine: linux-nvidia (a label)
- GPU: NVIDIA GeForce RTX 4080 SUPER
- Driver: 615.71.09 (its CUDA: 13.4)
- CUDA: 13.5
- TensorRT: 11.5.0.63
- Clocks (nvidia-smi, MHz) before: clocks.sm 210, clocks.mem 405, clocks.max.sm 3105, clocks.max.mem 11501; after: clocks.sm 2685, clocks.mem 11251, clocks.max.sm 3105, clocks.max.mem 11501; performance state: P8
- PCIe link after the last row: generation 4, 4 lanes of the card's 16: the frames and heatmaps cross it
- CPU: AMD Ryzen 7 9850X3D 8-Core Processor
- Commit: 4c3167469671
- Before: 2026-12-24T03:24:59+01:00, load average over 1, 5 and 15 minutes 0.99, 0.97, 1.0
- After: 2026-12-24T03:32:33+01:00, load average over 1, 5 and 15 minutes 1.0, 0.96, 0.99
- Frames: 1920 x 1200, batch 4; 500 sets of warm-up, then 10000 timed

TARGET (design §4.2): 12 ms median, 20 ms for 99.9%, four frames as one batch; not judged here.

A number from a GPU other than rig 1's RTX 5070 Ti is indicative only: the go/no-go is repeated there before the cameras are ordered (design §9).

| Model | Backbone | Input | Precision | Median ms | 99% ms | 99.9% ms | Max ms | Allocations after start | Failed | Not measured |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| timing-resnet-50@untrained | resnet_50 | 960 x 600 | fp16 | 10.752 | 11.070 | 11.220 | 11.342 | 3360000 | 0 | 0 |
| timing-resnet-50@untrained | resnet_50 | 960 x 600 | fp32 | 26.685 | 27.631 | 28.111 | 28.336 | 3800000 | 0 | 0 |

Allocations after start: `operator new` on the thread that ran pose, over the timed sets (C's malloc and CUDA's allocators are not seen); TensorRT's own, inside its library, are counted too (the test `RunAllocatesNothingAfterStart` tells them from ours). Times are nearest-rank. Not measured: keypoints of the last set without a finite peak; a row with any is timed too fast. Untrained networks are for timing only (design §9); `timing_net.json` of each says how it was built.
