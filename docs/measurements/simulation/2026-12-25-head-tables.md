# Simulation: the head's errors against the truth, the tables (2026-12-26)

**A simulation: invented head, drawn boards, noise from a random number generator. No camera, no animal.** Written by `tools/measure_head.py --rigs 40 --heads 1000` at commit 638c796b30c0. What it means is in the record beside it. No time was measured.

40 rigs, 1000 heads each, turned up to 120 degrees, nodded up to 40, tilted up to 30, up to 60 mm from the usual place along each axis. Points placed with 2 px of noise, x and y each, as the setting says.

## 1. The chance error against the stated noise

Of 100 heads, how many have a chance error within twice the noise the message states (`mm_noise`, `deg_noise`). The rule: 90 to 99.

| Cameras | x | y | z | turn | nod | tilt |
|---|---:|---:|---:|---:|---:|---:|
| left | 96.2 | 96.1 | 96.2 | 95.9 | 95.9 | 96.0 |
| right | 96.2 | 96.1 | 96.2 | 95.9 | 96.0 | 95.9 |
| front | 96.3 | 96.2 | 96.1 | 96.1 | 96.1 | 96.2 |
| left, right | 96.1 | 96.2 | 96.2 | 95.9 | 95.9 | 96.0 |
| left, front | 96.3 | 96.2 | 96.2 | 95.9 | 95.9 | 96.0 |
| right, front | 96.1 | 96.4 | 96.2 | 95.9 | 96.0 | 96.2 |
| all three | 96.3 | 96.3 | 96.4 | 96.0 | 96.0 | 96.2 |

The lowest and the highest of any one rig: 93.6 and 98.4.

## 2. How large each part is

Root mean square over all heads, mm and degrees.

| Cameras | Measured, of 100 | | x | y | z | turn | nod | tilt |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| left | 59.2 | **noise, stated** | 1.43 | 0.18 | 0.84 | 0.54 | 0.44 | 0.41 |
| |  | chance | 1.40 | 0.17 | 0.82 | 0.53 | 0.44 | 0.38 |
| |  | fixed | 0.60 | 0.58 | 0.54 | 0.30 | 0.26 | 0.28 |
| |  | total | 1.52 | 0.60 | 0.99 | 0.61 | 0.51 | 0.47 |
| |  | **total error, stated** | 1.54 | 0.59 | 1.01 | 0.63 | 0.52 | 0.51 |
| right | 58.3 | **noise, stated** | 1.43 | 0.18 | 0.85 | 0.54 | 0.44 | 0.41 |
| |  | chance | 1.41 | 0.17 | 0.83 | 0.53 | 0.44 | 0.39 |
| |  | fixed | 0.61 | 0.57 | 0.54 | 0.30 | 0.28 | 0.29 |
| |  | total | 1.54 | 0.60 | 0.99 | 0.61 | 0.52 | 0.49 |
| |  | **total error, stated** | 1.54 | 0.59 | 1.02 | 0.63 | 0.52 | 0.51 |
| front | 74.5 | **noise, stated** | 0.23 | 1.32 | 2.87 | 0.70 | 0.60 | 0.62 |
| |  | chance | 0.23 | 1.28 | 2.78 | 0.68 | 0.58 | 0.59 |
| |  | fixed | 0.60 | 0.58 | 0.56 | 0.30 | 0.27 | 0.28 |
| |  | total | 0.64 | 1.40 | 2.84 | 0.74 | 0.64 | 0.65 |
| |  | **total error, stated** | 0.61 | 1.44 | 2.93 | 0.77 | 0.66 | 0.69 |
| left, right | 89.1 | **noise, stated** | 0.60 | 0.10 | 0.31 | 0.38 | 0.28 | 0.28 |
| |  | chance | 0.59 | 0.10 | 0.31 | 0.37 | 0.27 | 0.27 |
| |  | fixed | 0.60 | 0.57 | 0.54 | 0.30 | 0.28 | 0.28 |
| |  | total | 0.85 | 0.58 | 0.62 | 0.47 | 0.39 | 0.39 |
| |  | **total error, stated** | 0.82 | 0.57 | 0.64 | 0.50 | 0.39 | 0.42 |
| left, front | 82.6 | **noise, stated** | 0.15 | 0.15 | 0.29 | 0.36 | 0.28 | 0.34 |
| |  | chance | 0.14 | 0.15 | 0.28 | 0.35 | 0.28 | 0.33 |
| |  | fixed | 0.60 | 0.57 | 0.54 | 0.30 | 0.27 | 0.28 |
| |  | total | 0.62 | 0.59 | 0.61 | 0.46 | 0.39 | 0.43 |
| |  | **total error, stated** | 0.58 | 0.58 | 0.63 | 0.49 | 0.40 | 0.46 |
| right, front | 82.3 | **noise, stated** | 0.15 | 0.15 | 0.29 | 0.36 | 0.28 | 0.34 |
| |  | chance | 0.14 | 0.15 | 0.28 | 0.35 | 0.28 | 0.33 |
| |  | fixed | 0.60 | 0.58 | 0.54 | 0.30 | 0.28 | 0.28 |
| |  | total | 0.62 | 0.60 | 0.61 | 0.46 | 0.39 | 0.44 |
| |  | **total error, stated** | 0.58 | 0.58 | 0.63 | 0.49 | 0.40 | 0.46 |
| all three | 99.0 | **noise, stated** | 0.16 | 0.07 | 0.11 | 0.25 | 0.21 | 0.23 |
| |  | chance | 0.15 | 0.07 | 0.11 | 0.24 | 0.20 | 0.22 |
| |  | fixed | 0.60 | 0.57 | 0.54 | 0.30 | 0.28 | 0.28 |
| |  | total | 0.62 | 0.58 | 0.55 | 0.39 | 0.34 | 0.36 |
| |  | **total error, stated** | 0.58 | 0.57 | 0.57 | 0.42 | 0.35 | 0.39 |

## 3. The total error against the stated one

Of 100 heads, how many lie within twice the total error the message states (`mm_error`, `deg_error`) of the true one. The rule, for the place and for the angles, each over its three numbers: 90 to 99. The offset is one a rig, so with three cameras these are nearly the shares of 40 rigs: chance alone moves each number by about 3 and a mean of three by about 2.

| Cameras | x | y | z | turn | nod | tilt | **place** | **angles** |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| left | 95.8 | 94.7 | 96.2 | 96.7 | 96.2 | 96.8 | 95.6 | 96.6 |
| right | 95.6 | 95.0 | 96.1 | 96.4 | 95.7 | 96.4 | 95.6 | 96.2 |
| front | 95.0 | 95.9 | 96.0 | 96.5 | 96.0 | 96.4 | 95.6 | 96.3 |
| left, right | 95.0 | 94.8 | 95.9 | 96.9 | 95.8 | 96.5 | 95.2 | 96.4 |
| left, front | 94.8 | 94.8 | 96.0 | 96.8 | 96.1 | 96.7 | 95.2 | 96.5 |
| right, front | 94.7 | 94.9 | 95.9 | 96.6 | 95.5 | 96.5 | 95.2 | 96.2 |
| all three | 94.9 | 94.8 | 95.9 | 97.1 | 95.7 | 96.5 | 95.2 | 96.4 |

The same against twice the stated noise alone, which is not made for it:

| Cameras | x | y | z | turn | nod | tilt |
|---|---:|---:|---:|---:|---:|---:|
| left | 93.4 | 38.8 | 88.9 | 90.5 | 89.3 | 88.9 |
| right | 93.2 | 38.2 | 88.7 | 90.1 | 88.1 | 87.9 |
| front | 45.9 | 93.2 | 95.5 | 93.6 | 92.9 | 93.2 |
| left, right | 55.0 | 22.3 | 42.2 | 85.1 | 77.8 | 79.7 |
| left, front | 32.5 | 27.0 | 41.0 | 85.9 | 82.5 | 84.7 |
| right, front | 32.4 | 26.7 | 41.7 | 85.5 | 82.3 | 84.1 |
| all three | 31.4 | 18.2 | 28.4 | 77.1 | 73.3 | 76.6 |

## 4. The fixed offset, one a rig

The head at the usual place, straight, without noise, all cameras.

| | x | y | z | turn | nod | tilt |
|---|---:|---:|---:|---:|---:|---:|
| root mean square over the rigs | 0.57 | 0.54 | 0.51 | 0.27 | 0.26 | 0.27 |
| mean | 0.00 | -0.14 | -0.04 | 0.02 | -0.04 | 0.05 |
| largest | 1.36 | 1.16 | 1.05 | 0.68 | 0.61 | 0.58 |
| stated: the calibration's file | 0.52 | 0.52 | 0.52 | 0.24 | 0.25 | 0.25 |
| stated: the shape's file, its zero | 0.01 | 0.01 | 0.01 | 0.18 | 0.12 | 0.13 |
| stated: both and the shape's points, in the total error | 0.52 | 0.52 | 0.52 | 0.30 | 0.27 | 0.28 |
| rigs within 1 stated error | 22 | 26 | 26 | 30 | 29 | 30 |
| rigs within 2 stated errors | 38 | 39 | 39 | 39 | 39 | 38 |

Sessions of board pictures that the tool refused, and that were taken again: 4.

## 5. Heads sent as measured, more than 4 stated errors off

In any of the six numbers. By chance: the chance error against the stated noise. In total: the total one against the total error.

| Case | Cameras | Sent | By chance | In total |
|---|---|---:|---:|---:|
| noise alone | left | 23678 | 7 | 4 |
| noise alone | right | 23309 | 7 | 7 |
| noise alone | front | 29816 | 9 | 7 |
| noise alone | left, right | 35658 | 9 | 3 |
| noise alone | left, front | 33024 | 11 | 4 |
| noise alone | right, front | 32921 | 10 | 2 |
| noise alone | all three | 39610 | 4 | 2 |
| points missing | left | 11580 | 4 | 3 |
| points missing | right | 11421 | 3 | 4 |
| points missing | front | 15185 | 2 | 1 |
| points missing | left, right | 22413 | 9 | 2 |
| points missing | left, front | 23988 | 7 | 1 |
| points missing | right, front | 23764 | 7 | 0 |
| points missing | all three | 32774 | 4 | 0 |
| one hidden point in ten guessed | left | 22687 | 51 | 19 |
| one hidden point in ten guessed | right | 22387 | 49 | 18 |
| one hidden point in ten guessed | front | 28762 | 43 | 20 |
| one hidden point in ten guessed | left, right | 30304 | 177 | 28 |
| one hidden point in ten guessed | left, front | 31414 | 94 | 17 |
| one hidden point in ten guessed | right, front | 31359 | 92 | 19 |
| one hidden point in ten guessed | all three | 34177 | 75 | 6 |
| every hidden point guessed | left | 14945 | 526 | 257 |
| every hidden point guessed | right | 14881 | 477 | 213 |
| every hidden point guessed | front | 18746 | 391 | 192 |
| every hidden point guessed | left, right | 8720 | 214 | 43 |
| every hidden point guessed | left, front | 18635 | 350 | 63 |
| every hidden point guessed | right, front | 18417 | 305 | 66 |
| every hidden point guessed | all three | 9582 | 105 | 9 |

## 6. Beside the design's table, points placed to 2 px

The worst of the three angles, one standard deviation, degrees: chance / total (heads measured, of 100).

| | | Straight | Turned 60 | Turned 90 |
|---|---|---:|---:|---:|
| Usual place | design | about 2 | about 2 | about 3 |
| | here | 0.18 / 0.33 (100) | 0.17 / 0.32 (100) | 0.21 / 0.35 (99) |
| 6 cm lower | design | about 2.5 | about 2 | 3 to 4 |
| | here | 0.20 / 0.33 (100) | 0.19 / 0.34 (99) | 0.24 / 0.37 (99) |
| 8 cm lower | design | about 2.5 | about 2.5 | 4 to 12 |
| | here | 0.20 / 0.34 (100) | 0.25 / 0.37 (98) | 0.31 / 0.41 (100) |
| Side cameras alone, usual place | design | 5 to 6 | about 2 | 3 to 4 |
| | here | 0.29 / 0.40 (100) | 0.20 / 0.34 (97) | 0.31 / 0.41 (66) |
| Front camera alone, usual place | design | about 5 | 6 to 8 | no angle |
| | here | 0.34 / 0.43 (98) | 0.70 / 0.75 (100) | 0.58 / 0.63 (97) |

## 7. Beside the design's table, points placed to 7 px

The worst of the three angles, one standard deviation, degrees: chance / total (heads measured, of 100).

| | | Straight | Turned 60 | Turned 90 |
|---|---|---:|---:|---:|
| Usual place | design | about 2 | about 2 | about 3 |
| | here | 0.64 / 0.74 (100) | 0.57 / 0.67 (100) | 0.72 / 0.79 (99) |
| 6 cm lower | design | about 2.5 | about 2 | 3 to 4 |
| | here | 0.68 / 0.77 (100) | 0.66 / 0.74 (99) | 0.84 / 0.92 (99) |
| 8 cm lower | design | about 2.5 | about 2.5 | 4 to 12 |
| | here | 0.69 / 0.79 (100) | 0.86 / 0.94 (98) | 1.11 / 1.17 (100) |
| Side cameras alone, usual place | design | 5 to 6 | about 2 | 3 to 4 |
| | here | 1.02 / 1.09 (100) | 0.68 / 0.78 (98) | 1.10 / 1.17 (68) |
| Front camera alone, usual place | design | about 5 | 6 to 8 | no angle |
| | here | 1.17 / 1.22 (98) | 2.48 / 2.51 (100) | 2.05 / 2.07 (97) |

## 8. A head at rest

Held still at 3 poses a rig, 5 s each. The points' errors, always 2 px, are new in each set, or wander and are forgotten in the time given. Of 100 sets, how many say on / off / not measured. A head at rest is never truly "off" for still, nor "on" for turning.

| Errors | Front camera | still, 10 mm and 10 deg over 0.2 s | still, 2 mm and 2 deg over 0.5 s | turning, 50 deg/s over 0.2 s | turning, 5 deg/s over 0.5 s |
|---|---|---:|---:|---:|---:|
| new in each set | every set | 95.4 / 0.0 / 4.6 | 89.9 / 0.0 / 10.1 | 0.0 / 99.8 / 0.2 | 0.0 / 99.8 / 0.2 |
| new in each set | every second set | 85.9 / 0.0 / 14.1 | 72.4 / 0.0 / 27.6 | 0.0 / 99.2 / 0.8 | 0.0 / 99.2 / 0.8 |
| forgotten in 0.1 s | every set | 97.6 / 0.0 / 2.4 | 94.6 / 0.0 / 5.4 | 0.0 / 99.8 / 0.2 | 0.0 / 99.8 / 0.2 |
| forgotten in 0.1 s | every second set | 90.9 / 0.0 / 9.1 | 81.4 / 0.0 / 18.6 | 0.0 / 99.2 / 0.8 | 0.0 / 99.2 / 0.8 |
| forgotten in 1 s | every set | 98.7 / 0.0 / 1.3 | 97.9 / 0.0 / 2.1 | 0.0 / 99.6 / 0.4 | 0.0 / 99.6 / 0.4 |
| forgotten in 1 s | every second set | 96.2 / 0.0 / 3.8 | 93.7 / 0.0 / 6.3 | 0.0 / 99.1 / 0.9 | 0.0 / 99.1 / 0.9 |
| forgotten in 10 s | every set | 100.0 / 0.0 / 0.0 | 99.9 / 0.0 / 0.1 | 0.0 / 100.0 / 0.0 | 0.0 / 100.0 / 0.0 |
| forgotten in 10 s | every second set | 98.9 / 0.0 / 1.1 | 98.5 / 0.0 / 1.5 | 0.0 / 99.7 / 0.3 | 0.0 / 99.7 / 0.3 |

Their chance errors: of 100 heads, how many are within twice the stated noise; and the turn's chance error, degrees, that is left in a mean over 1 s (100 sets), beside the stated noise of one set.

| Errors | Front camera | x | y | z | turn | nod | tilt | turn: mean over 1 s | turn: stated noise |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| new in each set | every set | 96.1 | 96.2 | 96.1 | 96.1 | 96.0 | 96.1 | 0.02 | 0.20 |
| new in each set | every second set | 96.1 | 96.3 | 96.2 | 96.1 | 96.0 | 96.1 | 0.02 | 0.24 |
| forgotten in 0.1 s | every set | 96.2 | 95.9 | 96.3 | 96.1 | 96.3 | 95.9 | 0.08 | 0.20 |
| forgotten in 0.1 s | every second set | 96.1 | 95.9 | 96.3 | 96.1 | 96.2 | 95.9 | 0.09 | 0.24 |
| forgotten in 1 s | every set | 95.4 | 95.8 | 95.9 | 96.1 | 96.8 | 96.2 | 0.17 | 0.20 |
| forgotten in 1 s | every second set | 95.8 | 96.0 | 95.9 | 96.2 | 96.7 | 96.1 | 0.18 | 0.24 |
| forgotten in 10 s | every set | 94.5 | 96.8 | 96.7 | 96.8 | 97.3 | 96.0 | 0.19 | 0.20 |
| forgotten in 10 s | every second set | 94.7 | 96.5 | 96.2 | 96.5 | 97.0 | 95.7 | 0.20 | 0.24 |

## 9. A head that turns at 100 degrees a second

Of 100 sets, how many say on / off / not measured.

| Front camera | still, 10 mm and 10 deg over 0.2 s | still, 2 mm and 2 deg over 0.5 s | turning, 50 deg/s over 0.2 s | turning, 5 deg/s over 0.5 s |
|---|---:|---:|---:|---:|
| every set | 0.0 / 99.9 / 0.1 | 0.0 / 99.9 / 0.1 | 99.9 / 0.0 / 0.1 | 99.9 / 0.0 / 0.1 |
| every second set | 0.0 / 99.6 / 0.4 | 0.0 / 99.6 / 0.4 | 99.6 / 0.0 / 0.4 | 99.6 / 0.0 / 0.4 |

## 10. With the stereoscope in

The three face cameras are blocked. Heads and signals that said anything but "not measured: blocked": 0 of 60000.

## 11. With a shape from a scan

The same rigs. Each has a scan of its own, whose points and places of the zero were marked off by as much as the marks state: here 0.5 to 2 mm, and that stays the same in every set.

Of 100 heads, how many have a chance error within twice the stated noise. The rule: 90 to 99.

| Cameras | x | y | z | turn | nod | tilt |
|---|---:|---:|---:|---:|---:|---:|
| left | 93.8 | 94.2 | 93.8 | 93.0 | 92.2 | 94.7 |
| right | 93.8 | 94.5 | 93.9 | 93.3 | 92.6 | 94.5 |
| front | 95.3 | 95.1 | 95.1 | 94.8 | 94.4 | 95.3 |
| left, right | 93.4 | 94.6 | 93.4 | 94.2 | 94.0 | 95.3 |
| left, front | 95.6 | 94.5 | 94.3 | 95.2 | 95.0 | 95.7 |
| right, front | 95.5 | 94.4 | 94.2 | 95.0 | 94.8 | 95.8 |
| all three | 95.4 | 95.6 | 95.4 | 95.4 | 95.4 | 95.8 |

Of 100 heads, how many lie within twice the stated total error of the true one. The rule, for the place and for the angles: 90 to 99.

| Cameras | x | y | z | turn | nod | tilt | **place** | **angles** |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| left | 94.6 | 96.7 | 94.4 | 95.8 | 95.0 | 96.5 | 95.2 | 95.8 |
| right | 95.3 | 96.3 | 94.1 | 95.3 | 96.0 | 94.6 | 95.3 | 95.3 |
| front | 96.8 | 95.5 | 95.3 | 95.5 | 96.0 | 96.1 | 95.9 | 95.9 |
| left, right | 95.7 | 96.0 | 95.3 | 95.8 | 95.7 | 95.6 | 95.7 | 95.7 |
| left, front | 97.3 | 96.2 | 97.0 | 95.9 | 96.4 | 96.2 | 96.8 | 96.2 |
| right, front | 97.3 | 96.0 | 97.8 | 95.8 | 96.5 | 94.5 | 97.0 | 95.6 |
| all three | 97.5 | 96.2 | 97.7 | 95.9 | 96.3 | 95.3 | 97.2 | 95.8 |

How large each part is with all three cameras, root mean square, mm and degrees.

|   | x | y | z | turn | nod | tilt |
|---|---:|---:|---:|---:|---:|---:|
| **noise, stated** | 0.21 | 0.09 | 0.14 | 0.40 | 0.34 | 0.35 |
| chance | 0.29 | 0.09 | 0.18 | 0.42 | 0.39 | 0.35 |
| fixed | 0.73 | 0.63 | 0.61 | 1.55 | 1.45 | 1.46 |
| total | 0.76 | 0.64 | 0.63 | 1.60 | 1.49 | 1.50 |
| **total error, stated** | 0.77 | 0.67 | 0.69 | 1.65 | 1.52 | 1.57 |

A head at rest, as in section 8: on / off / not measured, of 100 sets.

| Errors | Front camera | still, 10 mm and 10 deg over 0.2 s | still, 2 mm and 2 deg over 0.5 s | turning, 50 deg/s over 0.2 s | turning, 5 deg/s over 0.5 s |
|---|---|---:|---:|---:|---:|
| new in each set | every set | 99.6 / 0.0 / 0.4 | 95.4 / 0.0 / 4.6 | 0.0 / 100.0 / 0.0 | 0.0 / 100.0 / 0.0 |
| new in each set | every second set | 91.8 / 0.0 / 8.2 | 47.6 / 0.0 / 52.4 | 0.0 / 99.0 / 1.0 | 0.0 / 98.9 / 1.1 |
| forgotten in 0.1 s | every set | 99.9 / 0.0 / 0.1 | 98.4 / 0.0 / 1.6 | 0.0 / 100.0 / 0.0 | 0.0 / 100.0 / 0.0 |
| forgotten in 0.1 s | every second set | 93.6 / 0.0 / 6.4 | 68.2 / 0.0 / 31.8 | 0.0 / 98.9 / 1.1 | 0.0 / 98.8 / 1.2 |
| forgotten in 1 s | every set | 99.6 / 0.0 / 0.4 | 99.4 / 0.0 / 0.6 | 0.0 / 99.8 / 0.2 | 0.0 / 99.8 / 0.2 |
| forgotten in 1 s | every second set | 95.8 / 0.0 / 4.2 | 86.5 / 0.0 / 13.5 | 0.0 / 99.0 / 1.0 | 0.0 / 98.9 / 1.1 |
| forgotten in 10 s | every set | 100.0 / 0.0 / 0.0 | 99.9 / 0.0 / 0.1 | 0.0 / 100.0 / 0.0 | 0.0 / 100.0 / 0.0 |
| forgotten in 10 s | every second set | 96.9 / 0.0 / 3.1 | 92.1 / 0.0 / 7.9 | 0.0 / 98.8 / 1.2 | 0.0 / 98.8 / 1.2 |

A head that turns at 100 degrees a second, as in section 9.

| Front camera | still, 10 mm and 10 deg over 0.2 s | still, 2 mm and 2 deg over 0.5 s | turning, 50 deg/s over 0.2 s | turning, 5 deg/s over 0.5 s |
|---|---:|---:|---:|---:|
| every set | 0.0 / 100.0 / 0.0 | 0.0 / 100.0 / 0.0 | 100.0 / 0.0 / 0.0 | 100.0 / 0.0 / 0.0 |
| every second set | 0.0 / 84.4 / 15.6 | 0.0 / 99.6 / 0.4 | 96.6 / 0.0 / 3.4 | 99.6 / 0.0 / 0.4 |

A head that turns as far as the contract needs to promise "off" for still, 10 mm and 10 deg over 0.2 s, and 1.28 errors of a difference more, worked out for each rig from the largest fit error of its own session: 102 to 130 degrees a second. The rule: off in more than 90 of 100 sets.

| Front camera | on / off / not measured | the lowest rig's off |
|---|---:|---:|
| every set | 0.0 / 100.0 / 0.0 | 98.3 |
| every second set | 0.0 / 99.5 / 0.5 | 92.5 |

A head at rest, seen by the side cameras alone, each point under the likelihood's floor in 5 of 100 sets, each by itself.

| Shape | still, 10 mm and 10 deg over 0.2 s | still, 2 mm and 2 deg over 0.5 s | turning, 50 deg/s over 0.2 s | turning, 5 deg/s over 0.5 s |
|---|---:|---:|---:|---:|
| from a scan | 70.3 / 0.0 / 29.7 | 10.2 / 0.0 / 89.8 | 0.0 / 96.4 / 3.6 | 0.0 / 95.3 / 4.7 |
| from video | 71.5 / 0.0 / 28.5 | 54.3 / 0.0 / 45.7 | 0.0 / 97.6 / 2.4 | 0.0 / 97.6 / 2.4 |

Sections 8 and 11 together: sets in which a head at rest was said to move or to turn: 0.
