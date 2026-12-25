# Simulation: the head's errors against the truth, the tables (2026-12-25)

**A simulation: invented head, drawn boards, noise from a random number generator. No camera, no animal.** Written by `tools/measure_head.py --rigs 40 --heads 1000` at commit ed35167fe321. What it means is in the record beside it. No time was measured.

40 rigs, 1000 heads each, turned up to 120 degrees, nodded up to 40, tilted up to 30, up to 60 mm from the usual place along each axis. Points placed with 2 px of noise, x and y each, as the setting says.

## 1. The chance error against the claimed one

Of 100 heads, how many have a chance error within twice the claimed one. The rule: 90 to 99.

| Cameras | x | y | z | turn | nod | tilt |
|---|---:|---:|---:|---:|---:|---:|
| left | 96.2 | 96.1 | 96.2 | 95.9 | 96.0 | 96.1 |
| right | 96.2 | 96.2 | 96.2 | 96.0 | 96.0 | 96.0 |
| front | 96.3 | 96.2 | 96.1 | 96.1 | 96.1 | 96.2 |
| left, right | 96.1 | 96.2 | 96.3 | 95.9 | 96.0 | 96.0 |
| left, front | 96.3 | 96.3 | 96.2 | 96.0 | 95.9 | 96.0 |
| right, front | 96.2 | 96.4 | 96.2 | 95.9 | 96.1 | 96.2 |
| all three | 96.3 | 96.3 | 96.4 | 96.0 | 96.0 | 96.2 |

The lowest and the highest of any one rig: 93.6 and 98.4.

## 2. How large each part is

Root mean square over all heads, mm and degrees.

| Cameras | Measured, of 100 | | x | y | z | turn | nod | tilt |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| left | 59.2 | claimed | 1.44 | 0.18 | 0.84 | 0.54 | 0.44 | 0.41 |
| |  | chance | 1.40 | 0.17 | 0.82 | 0.53 | 0.44 | 0.38 |
| |  | fixed | 0.60 | 0.58 | 0.54 | 0.30 | 0.26 | 0.28 |
| |  | total | 1.52 | 0.60 | 0.99 | 0.61 | 0.51 | 0.47 |
| right | 58.3 | claimed | 1.43 | 0.18 | 0.85 | 0.54 | 0.44 | 0.41 |
| |  | chance | 1.41 | 0.17 | 0.83 | 0.53 | 0.44 | 0.39 |
| |  | fixed | 0.61 | 0.57 | 0.54 | 0.30 | 0.28 | 0.29 |
| |  | total | 1.54 | 0.60 | 0.99 | 0.61 | 0.52 | 0.49 |
| front | 74.5 | claimed | 0.23 | 1.32 | 2.87 | 0.70 | 0.60 | 0.62 |
| |  | chance | 0.23 | 1.28 | 2.78 | 0.68 | 0.58 | 0.59 |
| |  | fixed | 0.60 | 0.58 | 0.56 | 0.30 | 0.27 | 0.28 |
| |  | total | 0.64 | 1.40 | 2.84 | 0.74 | 0.64 | 0.65 |
| left, right | 89.1 | claimed | 0.60 | 0.10 | 0.31 | 0.38 | 0.28 | 0.28 |
| |  | chance | 0.59 | 0.10 | 0.31 | 0.37 | 0.27 | 0.27 |
| |  | fixed | 0.60 | 0.57 | 0.54 | 0.30 | 0.28 | 0.28 |
| |  | total | 0.85 | 0.58 | 0.62 | 0.47 | 0.39 | 0.39 |
| left, front | 82.6 | claimed | 0.15 | 0.15 | 0.29 | 0.36 | 0.29 | 0.34 |
| |  | chance | 0.14 | 0.15 | 0.28 | 0.35 | 0.28 | 0.33 |
| |  | fixed | 0.60 | 0.57 | 0.54 | 0.30 | 0.27 | 0.28 |
| |  | total | 0.62 | 0.59 | 0.61 | 0.46 | 0.39 | 0.43 |
| right, front | 82.3 | claimed | 0.15 | 0.15 | 0.29 | 0.36 | 0.28 | 0.34 |
| |  | chance | 0.14 | 0.15 | 0.28 | 0.35 | 0.28 | 0.33 |
| |  | fixed | 0.60 | 0.58 | 0.54 | 0.30 | 0.28 | 0.28 |
| |  | total | 0.62 | 0.60 | 0.61 | 0.46 | 0.39 | 0.44 |
| all three | 99.0 | claimed | 0.16 | 0.07 | 0.11 | 0.25 | 0.21 | 0.23 |
| |  | chance | 0.15 | 0.07 | 0.11 | 0.24 | 0.20 | 0.22 |
| |  | fixed | 0.60 | 0.57 | 0.54 | 0.30 | 0.28 | 0.28 |
| |  | total | 0.62 | 0.58 | 0.55 | 0.39 | 0.34 | 0.36 |

## 3. The total against what is claimed

Of 100 heads, how many have a **total** error within twice the claimed one.

| Cameras | x | y | z | turn | nod | tilt |
|---|---:|---:|---:|---:|---:|---:|
| left | 93.4 | 38.8 | 89.0 | 90.5 | 89.3 | 88.9 |
| right | 93.2 | 38.3 | 88.8 | 90.2 | 88.1 | 87.9 |
| front | 45.9 | 93.2 | 95.6 | 93.6 | 92.9 | 93.2 |
| left, right | 55.0 | 22.3 | 42.3 | 85.2 | 77.9 | 79.8 |
| left, front | 32.5 | 27.1 | 41.0 | 86.0 | 82.6 | 84.7 |
| right, front | 32.4 | 26.7 | 41.7 | 85.5 | 82.4 | 84.1 |
| all three | 31.4 | 18.2 | 28.5 | 77.2 | 73.4 | 76.7 |

The same when the stated errors of the zero (`zero_error_deg`) and of the calibration's directions are added to the claimed angles' errors, in quadrature. The place has no such stated error.

| Cameras | turn | nod | tilt |
|---|---:|---:|---:|
| left | 96.1 | 96.1 | 96.0 |
| right | 95.9 | 95.6 | 95.6 |
| front | 96.1 | 95.9 | 96.0 |
| left, right | 96.1 | 95.6 | 95.3 |
| left, front | 96.1 | 95.9 | 95.6 |
| right, front | 95.8 | 95.4 | 95.5 |
| all three | 96.2 | 95.4 | 95.2 |

## 4. The fixed offset, one a rig

The head at the usual place, straight, without noise, all cameras.

| | x | y | z | turn | nod | tilt |
|---|---:|---:|---:|---:|---:|---:|
| root mean square over the rigs | 0.57 | 0.54 | 0.51 | 0.27 | 0.26 | 0.27 |
| mean | 0.00 | -0.14 | -0.04 | 0.02 | -0.04 | 0.05 |
| largest | 1.36 | 1.16 | 1.05 | 0.68 | 0.61 | 0.58 |
| stated: the zero | none | none | none | 0.18 | 0.12 | 0.13 |
| stated: the calibration's directions | none | none | none | 0.25 | 0.25 | 0.25 |
| rigs within 1 stated error, both together | | | | 30 | 29 | 30 |
| rigs within 2 | | | | 39 | 39 | 38 |

Sessions of board pictures that the tool refused, and that were taken again: 4.

## 5. Heads sent as measured, more than 4 claimed errors off

In any of the six numbers. By chance: what noise and wrong points do. In total: with the fixed offset.

| Case | Cameras | Sent | By chance | In total |
|---|---|---:|---:|---:|
| noise alone | left | 23678 | 7 | 8119 |
| noise alone | right | 23309 | 7 | 8043 |
| noise alone | front | 29816 | 9 | 7034 |
| noise alone | left, right | 35658 | 9 | 26442 |
| noise alone | left, front | 33024 | 11 | 26192 |
| noise alone | right, front | 32921 | 10 | 26210 |
| noise alone | all three | 39610 | 4 | 35025 |
| points missing | left | 11580 | 4 | 3474 |
| points missing | right | 11421 | 3 | 3432 |
| points missing | front | 15185 | 2 | 2995 |
| points missing | left, right | 22413 | 9 | 15309 |
| points missing | left, front | 23988 | 6 | 16906 |
| points missing | right, front | 23764 | 7 | 16834 |
| points missing | all three | 32774 | 4 | 26548 |
| one hidden point in ten guessed | left | 22687 | 51 | 7871 |
| one hidden point in ten guessed | right | 22387 | 49 | 7797 |
| one hidden point in ten guessed | front | 28762 | 43 | 6879 |
| one hidden point in ten guessed | left, right | 30304 | 176 | 23833 |
| one hidden point in ten guessed | left, front | 31414 | 93 | 25350 |
| one hidden point in ten guessed | right, front | 31359 | 92 | 25351 |
| one hidden point in ten guessed | all three | 34177 | 74 | 30806 |
| every hidden point guessed | left | 14945 | 526 | 5951 |
| every hidden point guessed | right | 14881 | 476 | 5878 |
| every hidden point guessed | front | 18746 | 391 | 5148 |
| every hidden point guessed | left, right | 8720 | 214 | 8003 |
| every hidden point guessed | left, front | 18635 | 347 | 16554 |
| every hidden point guessed | right, front | 18417 | 303 | 16327 |
| every hidden point guessed | all three | 9582 | 104 | 9186 |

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
| new in each set | every set | 99.8 / 0.0 / 0.2 | 99.8 / 0.0 / 0.2 | 0.0 / 99.8 / 0.2 | 0.0 / 99.8 / 0.2 |
| new in each set | every second set | 99.2 / 0.0 / 0.8 | 99.0 / 0.0 / 1.0 | 0.0 / 99.2 / 0.8 | 0.0 / 99.2 / 0.8 |
| forgotten in 0.1 s | every set | 99.8 / 0.0 / 0.2 | 99.8 / 0.0 / 0.2 | 0.0 / 99.8 / 0.2 | 0.0 / 99.8 / 0.2 |
| forgotten in 0.1 s | every second set | 99.2 / 0.0 / 0.8 | 99.1 / 0.0 / 0.9 | 0.0 / 99.2 / 0.8 | 0.0 / 99.2 / 0.8 |
| forgotten in 1 s | every set | 99.5 / 0.0 / 0.5 | 99.6 / 0.0 / 0.4 | 0.0 / 99.6 / 0.4 | 0.0 / 99.6 / 0.4 |
| forgotten in 1 s | every second set | 99.0 / 0.0 / 1.0 | 99.1 / 0.0 / 0.9 | 0.0 / 99.1 / 0.9 | 0.0 / 99.1 / 0.9 |
| forgotten in 10 s | every set | 100.0 / 0.0 / 0.0 | 100.0 / 0.0 / 0.0 | 0.0 / 100.0 / 0.0 | 0.0 / 100.0 / 0.0 |
| forgotten in 10 s | every second set | 99.7 / 0.0 / 0.3 | 99.7 / 0.0 / 0.3 | 0.0 / 99.7 / 0.3 | 0.0 / 99.7 / 0.3 |

Their chance errors: of 100 heads, how many are within twice the claimed error; and the turn's chance error, degrees, that is left in a mean over 1 s (100 sets), beside the claimed error of one set.

| Errors | Front camera | x | y | z | turn | nod | tilt | turn: mean over 1 s | turn: claimed |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| new in each set | every set | 96.2 | 96.2 | 96.2 | 96.1 | 96.0 | 96.2 | 0.02 | 0.20 |
| new in each set | every second set | 96.1 | 96.3 | 96.2 | 96.2 | 96.1 | 96.1 | 0.02 | 0.24 |
| forgotten in 0.1 s | every set | 96.2 | 96.0 | 96.4 | 96.1 | 96.3 | 95.9 | 0.08 | 0.20 |
| forgotten in 0.1 s | every second set | 96.1 | 96.0 | 96.3 | 96.1 | 96.2 | 95.9 | 0.09 | 0.24 |
| forgotten in 1 s | every set | 95.5 | 95.9 | 95.9 | 96.1 | 96.8 | 96.3 | 0.17 | 0.20 |
| forgotten in 1 s | every second set | 95.8 | 96.0 | 96.0 | 96.3 | 96.7 | 96.1 | 0.18 | 0.24 |
| forgotten in 10 s | every set | 94.5 | 96.9 | 96.7 | 96.8 | 97.3 | 96.0 | 0.19 | 0.20 |
| forgotten in 10 s | every second set | 94.7 | 96.5 | 96.2 | 96.5 | 97.0 | 95.7 | 0.20 | 0.24 |

## 9. A head that turns at 100 degrees a second

Of 100 sets, how many say on / off / not measured.

| Front camera | still, 10 mm and 10 deg over 0.2 s | still, 2 mm and 2 deg over 0.5 s | turning, 50 deg/s over 0.2 s | turning, 5 deg/s over 0.5 s |
|---|---:|---:|---:|---:|
| every set | 0.0 / 99.9 / 0.1 | 0.0 / 99.9 / 0.1 | 99.9 / 0.0 / 0.1 | 99.9 / 0.0 / 0.1 |
| every second set | 0.0 / 99.6 / 0.4 | 0.0 / 99.6 / 0.4 | 99.6 / 0.0 / 0.4 | 99.6 / 0.0 / 0.4 |

## 10. With the stereoscope in

The three face cameras are blocked. Heads and signals that said anything but "not measured: blocked": 0 of 60000.
