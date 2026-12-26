# Simulation: how well heartbeats and breaths are found, the tables (2026-12-26)

Written by `tools/measure_body.py --found` at commit `a60ba7f0f3d4` on a laptop (Apple M3 Max). **Simulated signals: no sensor, no card and no animal.** What the numbers mean and what they cannot show: [the record](2026-12-26-beats-and-breaths.md).

C++'s `Body` on 20 sessions of 10 minutes of each sort, a card of 2000 samples a second, blocks of 10 ms. Seeds 0 to 19 are the tests', on which the settings were chosen; the new ones, 40 to 59, were drawn for this and for all other sorts.

## 1. Against the limits

All sessions of a sort together; in brackets the worst single session, and how many of the 20 would miss the limit by themselves. For the stated error the worst is the lowest; a session with more than 99 % misses too. **The limits are set for the standard session**; the other sorts are held against the same ones to compare.

| Sessions | | Limit | Beat | Breath in | Breath out |
|---|---|---|---:|---:|---:|
| standard, the tests' seeds | found, of those owed, % | at least 95 | 96.32 (92.6; 3) | 98.23 (92.7; 1) | 98.18 (92.7; 1) |
| standard, the tests' seeds | false, of those sent, % | at most 2 | 0.46 (1.1; 0) | 0.47 (1.4; 0) | 0.39 (0.9; 0) |
| standard, the tests' seeds | within 25 ms (beat), 100 ms (breath), % | at least 95 | 99.74 (99.1; 0) | 99.68 (99.1; 0) | 99.47 (98.8; 0) |
| standard, the tests' seeds | within twice the stated error, % | 90 to 99 | 94.11 (34.7; 14) | 94.72 (55.1; 13) | 91.84 (9.6; 12) |
| standard, new seeds | found, of those owed, % | at least 95 | 96.73 (93.5; 2) | 98.44 (95.2; 0) | 98.43 (94.9; 1) |
| standard, new seeds | false, of those sent, % | at most 2 | 0.37 (0.8; 0) | 0.34 (1.0; 0) | 0.39 (1.2; 0) |
| standard, new seeds | within 25 ms (beat), 100 ms (breath), % | at least 95 | 99.76 (99.4; 0) | 99.59 (98.8; 0) | 99.78 (99.4; 0) |
| standard, new seeds | within twice the stated error, % | 90 to 99 | 94.62 (33.7; 13) | 94.83 (55.7; 12) | 91.35 (9.2; 14) |
| steady | found, of those owed, % | at least 95 | 98.78 (95.9; 0) | 99.74 (97.4; 0) | 99.72 (97.0; 0) |
| steady | false, of those sent, % | at most 2 | 0.00 (0.0; 0) | 0.01 (0.3; 0) | 0.00 (0.0; 0) |
| steady | within 25 ms (beat), 100 ms (breath), % | at least 95 | 100.00 (100.0; 0) | 99.99 (99.7; 0) | 100.00 (100.0; 0) |
| steady | within twice the stated error, % | 90 to 99 | 93.94 (36.3; 15) | 96.36 (65.6; 18) | 90.89 (9.3; 17) |
| rising | found, of those owed, % | at least 95 | 99.62 (98.4; 0) | 99.63 (96.3; 0) | 99.58 (95.8; 0) |
| rising | false, of those sent, % | at most 2 | 0.00 (0.0; 0) | 0.00 (0.0; 0) | 0.00 (0.0; 0) |
| rising | within 25 ms (beat), 100 ms (breath), % | at least 95 | 100.00 (100.0; 0) | 99.99 (99.7; 0) | 100.00 (100.0; 0) |
| rising | within twice the stated error, % | 90 to 99 | 95.09 (34.2; 17) | 95.42 (60.1; 17) | 91.61 (7.8; 17) |
| restless | found, of those owed, % | at least 95 | **MISSED** 84.79 (79.9; 20) | **MISSED** 93.63 (86.8; 12) | **MISSED** 93.97 (88.0; 11) |
| restless | false, of those sent, % | at most 2 | **MISSED** 2.24 (3.2; 12) | **MISSED** 2.15 (4.4; 13) | 1.77 (3.1; 6) |
| restless | within 25 ms (beat), 100 ms (breath), % | at least 95 | 98.58 (97.9; 0) | 97.81 (95.7; 0) | 98.39 (97.1; 0) |
| restless | within twice the stated error, % | 90 to 99 | 92.45 (35.3; 3) | 92.88 (55.0; 3) | **MISSED** 89.70 (13.1; 3) |

**Missed, in this section or section 8:**

- restless, beat: found, of those owed 84.79 % (limit at least 95 %)
- restless, breath in: found, of those owed 93.63 % (limit at least 95 %)
- restless, breath out: found, of those owed 93.97 % (limit at least 95 %)
- restless, beat: false, of those sent 2.24 % (limit at most 2 %)
- restless, breath in: false, of those sent 2.15 % (limit at most 2 %)
- restless, breath out: within twice the stated error 89.70 % (limit 90 to 99 %)

## 2. How many there were, and what is not owed

| Sessions | | Beat | Breath in | Breath out |
|---|---|---:|---:|---:|
| standard, the tests' seeds | true events | 29410 | 7821 | 7819 |
| standard, the tests' seeds | of them owed | 29135 | 6617 | 6605 |
| standard, the tests' seeds | found, of ALL true ones, %; worst session | 95.7; 92.0 | 84.7; 79.7 | 84.8; 80.3 |
| standard, the tests' seeds | sent; of them false | 28274; 130 | 6656; 31 | 6657; 26 |
| standard, new seeds | true events | 29832 | 7837 | 7836 |
| standard, new seeds | of them owed | 29550 | 6622 | 6620 |
| standard, new seeds | found, of ALL true ones, %; worst session | 96.1; 92.8 | 84.9; 81.9 | 85.1; 81.6 |
| standard, new seeds | sent; of them false | 28782; 107 | 6675; 23 | 6695; 26 |
| steady | true events | 28646 | 7982 | 7983 |
| steady | of them owed | 28370 | 7775 | 7779 |
| steady | found, of ALL true ones, %; worst session | 98.1; 95.1 | 97.8; 95.6 | 97.7; 95.2 |
| steady | sent; of them false | 28108; 0 | 7805; 1 | 7803; 0 |
| rising | true events | 30968 | 7802 | 7797 |
| rising | of them owed | 30658 | 7591 | 7584 |
| rising | found, of ALL true ones, %; worst session | 99.0; 97.7 | 97.6; 94.3 | 97.7; 93.8 |
| rising | sent; of them false | 30656; 0 | 7613; 0 | 7616; 0 |
| restless | true events | 29832 | 7837 | 7836 |
| restless | of them owed | 29550 | 6622 | 6620 |
| restless | found, of ALL true ones, %; worst session | 84.3; 79.4 | 80.9; 74.1 | 81.4; 75.2 |
| restless | sent; of them false | 25724; 577 | 6477; 139 | 6493; 115 |

## 3. How far off, and what is said of it

Told less true, ms. The sensors' own error, which is most of it, is in it.

| Sessions | | Beat | Breath in | Breath out |
|---|---|---:|---:|---:|
| standard, the tests' seeds | the middle one | -1.2 | -1.0 | +13.2 |
| standard, the tests' seeds | 95 % lie within | 10.5 | 50.9 | 58.3 |
| standard, the tests' seeds | the furthest | 99 | 300 | 297 |
| standard, the tests' seeds | stated error, the middle one | 5.1 | 25.2 | 25.4 |
| standard, new seeds | the middle one | -1.2 | -0.3 | +13.6 |
| standard, new seeds | 95 % lie within | 10.4 | 50.6 | 58.4 |
| standard, new seeds | the furthest | 99 | 286 | 298 |
| standard, new seeds | stated error, the middle one | 5.1 | 25.2 | 25.4 |
| steady | the middle one | -1.3 | +0.5 | +14.8 |
| steady | 95 % lie within | 10.4 | 48.4 | 57.9 |
| steady | the furthest | 18 | 145 | 84 |
| steady | stated error, the middle one | 5.1 | 25.2 | 25.3 |
| rising | the middle one | -1.1 | -0.8 | +13.5 |
| rising | 95 % lie within | 10.2 | 49.8 | 57.3 |
| rising | the furthest | 25 | 115 | 87 |
| rising | stated error, the middle one | 5.1 | 25.2 | 25.3 |
| restless | the middle one | -1.3 | -1.5 | +13.2 |
| restless | 95 % lie within | 11.4 | 55.1 | 64.0 |
| restless | the furthest | 100 | 299 | 300 |
| restless | stated error, the middle one | 5.1 | 25.3 | 25.4 |

## 4. When it is known

From the true foot to the arrival of the last sample that was needed, ms, the simulated sensor's own delay included. Not in it: up to a block's length (10 ms here), the card's own delay, and the work.

| Sessions | | Beat | Breath in | Breath out |
|---|---|---:|---:|---:|
| standard, the tests' seeds | half are known within; 95 % within | 145; 155 | 310; 355 | 383; 449 |
| standard, new seeds | half are known within; 95 % within | 145; 155 | 310; 356 | 382; 445 |
| steady | half are known within; 95 % within | 146; 156 | 312; 353 | 384; 443 |
| rising | half are known within; 95 % within | 144; 155 | 310; 355 | 382; 447 |
| restless | half are known within; 95 % within | 145; 156 | 309; 355 | 381; 445 |

## 5. Not measured

Of the whole session, %, all sessions of a sort together, by the reason said. The breath's is one for both starts.

| Sessions | Sensor | Not measured (worst session) | card | sentinel | no_barcode | flat | clipped | unsteady | starting |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| standard, the tests' seeds | pulse | 4.0 (7.5) | 0.0 | 0.0 | 0.0 | 0.6 | 0.0 | 0.3 | 3.1 |
| standard, the tests' seeds | breath | 15.4 (20.7) | 0.0 | 0.0 | 0.0 | 3.6 | 0.0 | 4.9 | 7.0 |
| standard, new seeds | pulse | 3.7 (7.1) | 0.0 | 0.0 | 0.0 | 0.6 | 0.0 | 0.2 | 2.9 |
| standard, new seeds | breath | 15.5 (18.6) | 0.0 | 0.0 | 0.0 | 3.5 | 0.0 | 4.9 | 7.2 |
| steady | pulse | 1.9 (4.8) | 0.0 | 0.0 | 0.0 | 0.2 | 0.0 | 0.0 | 1.7 |
| steady | breath | 2.3 (4.6) | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.1 | 2.2 |
| rising | pulse | 1.3 (2.4) | 0.0 | 0.0 | 0.0 | 0.1 | 0.0 | 0.0 | 1.2 |
| rising | breath | 3.3 (7.2) | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.2 | 3.1 |
| restless | pulse | 14.6 (21.0) | 0.0 | 0.0 | 0.0 | 2.6 | 0.0 | 1.6 | 10.5 |
| restless | breath | 18.4 (24.6) | 0.0 | 0.0 | 0.0 | 3.2 | 0.0 | 6.5 | 8.7 |

## 6. The next one, foretold

`next`: the first foot still to come when an event is found, against the nearest true one. `at(0.5)`: the moment half way between two feet, asked for when an event is found; it is not given for breaths out.

| Sessions | | Beat | Breath in | Breath out |
|---|---|---:|---:|---:|
| standard, the tests' seeds | `next`: 95 % lie within, ms | 38 | 391 | 301 |
| standard, the tests' seeds | its stated error, the middle one, ms | 17 | 180 | 139 |
| standard, the tests' seeds | within twice the stated error, %; worst session | 93.3; 88.4 | 92.4; 89.5 | 92.6; 90.2 |
| standard, the tests' seeds | `at(0.5)`: 95 % lie within, ms; within twice the stated, % | 45; 93.4 | 202; 92.6 | – |
| standard, new seeds | `next`: 95 % lie within, ms | 38 | 397 | 304 |
| standard, new seeds | its stated error, the middle one, ms | 17 | 182 | 139 |
| standard, new seeds | within twice the stated error, %; worst session | 93.4; 88.8 | 92.6; 90.3 | 92.3; 88.7 |
| standard, new seeds | `at(0.5)`: 95 % lie within, ms; within twice the stated, % | 46; 93.3 | 204; 92.4 | – |
| steady | `next`: 95 % lie within, ms | 36 | 349 | 249 |
| steady | its stated error, the middle one, ms | 17 | 160 | 114 |
| steady | within twice the stated error, %; worst session | 93.6; 86.9 | 92.2; 90.7 | 92.3; 88.5 |
| steady | `at(0.5)`: 95 % lie within, ms; within twice the stated, % | 39; 94.2 | 178; 92.5 | – |
| rising | `next`: 95 % lie within, ms | 32 | 352 | 253 |
| rising | its stated error, the middle one, ms | 15 | 166 | 116 |
| rising | within twice the stated error, %; worst session | 94.1; 87.6 | 92.2; 90.5 | 92.6; 88.6 |
| rising | `at(0.5)`: 95 % lie within, ms; within twice the stated, % | 38; 94.6 | 180; 92.6 | – |
| restless | `next`: 95 % lie within, ms | 51 | 432 | 332 |
| restless | its stated error, the middle one, ms | 18 | 197 | 149 |
| restless | within twice the stated error, %; worst session | 92.5; 88.4 | 92.7; 89.9 | 92.5; 88.9 |
| restless | `at(0.5)`: 95 % lie within, ms; within twice the stated, % | 62; 92.2 | 237; 91.8 | – |

## 7. What the stated error stands on

Within twice the stated error, %, worked out from the same events (ARITHMETIC): the simulated sensors' delays are wrong by as much as their files say (5 ms and 25 ms, one standard deviation, both ASSUMED).

| Sessions | | Beat | Breath in | Breath out |
|---|---|---:|---:|---:|
| standard, new seeds | as simulated | 94.6 | 94.8 | 91.3 |
| standard, new seeds | were the delays exact, with the same stated error | 99.4 | 99.3 | 99.6 |
| standard, new seeds | were they exact, and only the noise's part stated | 70.4 | 63.5 | 28.3 |
| standard, new seeds | were they wrong by 1.5 times what the files say | 81.0 | 80.1 | 78.3 |
| standard, new seeds | by twice what the files say | 68.4 | 67.4 | 65.7 |

## 8. Blocks that arrive unevenly

The new standard sessions again. *Uneven*: each block late by an even chance of 0 to 5 ms (ASSUMED). *Once*: one block of the session late by 50 ms, and those behind it at the same moment. The samples are placed by the card's own count, which the least late blocks tie to the program's clock.

| Sessions | | Limit | Beat | Breath in | Breath out |
|---|---|---|---:|---:|---:|
| even | found, of those owed, % | at least 95 | 96.73 (93.5; 2) | 98.44 (95.2; 0) | 98.43 (94.9; 1) |
| even | false, of those sent, % | at most 2 | 0.37 (0.8; 0) | 0.34 (1.0; 0) | 0.39 (1.2; 0) |
| even | within 25 ms (beat), 100 ms (breath), % | at least 95 | 99.76 (99.4; 0) | 99.59 (98.8; 0) | 99.78 (99.4; 0) |
| even | within twice the stated error, % | 90 to 99 | 94.62 (33.7; 13) | 94.83 (55.7; 12) | 91.35 (9.2; 14) |
| uneven | found, of those owed, % | at least 95 | 96.73 (93.5; 2) | 98.44 (95.2; 0) | 98.43 (94.9; 1) |
| uneven | false, of those sent, % | at most 2 | 0.37 (0.8; 0) | 0.34 (1.0; 0) | 0.39 (1.2; 0) |
| uneven | within 25 ms (beat), 100 ms (breath), % | at least 95 | 99.77 (99.4; 0) | 99.59 (98.8; 0) | 99.78 (99.4; 0) |
| uneven | within twice the stated error, % | 90 to 99 | 94.70 (36.2; 13) | 94.86 (56.6; 12) | 91.32 (9.2; 14) |
| once | found, of those owed, % | at least 95 | 96.73 (93.5; 2) | 98.44 (95.2; 0) | 98.43 (94.9; 1) |
| once | false, of those sent, % | at most 2 | 0.37 (0.8; 0) | 0.34 (1.0; 0) | 0.39 (1.2; 0) |
| once | within 25 ms (beat), 100 ms (breath), % | at least 95 | 99.76 (99.4; 0) | 99.59 (98.8; 0) | 99.78 (99.4; 0) |
| once | within twice the stated error, % | 90 to 99 | 94.62 (33.7; 13) | 94.83 (55.7; 12) | 91.35 (9.2; 14) |
| uneven and once | found, of those owed, % | at least 95 | 96.73 (93.5; 2) | 98.44 (95.2; 0) | 98.43 (94.9; 1) |
| uneven and once | false, of those sent, % | at most 2 | 0.37 (0.8; 0) | 0.34 (1.0; 0) | 0.39 (1.2; 0) |
| uneven and once | within 25 ms (beat), 100 ms (breath), % | at least 95 | 99.77 (99.4; 0) | 99.59 (98.8; 0) | 99.78 (99.4; 0) |
| uneven and once | within twice the stated error, % | 90 to 99 | 94.70 (36.2; 13) | 94.86 (56.6; 12) | 91.32 (9.2; 14) |

| Sessions | | Beat | Breath in | Breath out |
|---|---|---:|---:|---:|
| even | told less true: the middle one; 95 % within, ms | -1.2; 10.4 | -0.3; 50.6 | +13.6; 58.4 |
| even | stated error, the middle one, ms | 5.08 | 25.20 | 25.36 |
| even | half are known within; 95 % within, ms | 145; 155 | 310; 356 | 382; 445 |
| even | `next`: 95 % within, ms; within twice the stated, % | 38; 93.4 | 397; 92.6 | 304; 92.3 |
| uneven | told less true: the middle one; 95 % within, ms | -1.1; 10.3 | -0.2; 50.5 | +13.7; 58.5 |
| uneven | stated error, the middle one, ms | 5.08 | 25.20 | 25.36 |
| uneven | half are known within; 95 % within, ms | 145; 155 | 310; 356 | 382; 445 |
| uneven | `next`: 95 % within, ms; within twice the stated, % | 38; 93.4 | 397; 92.6 | 304; 92.3 |
| once | told less true: the middle one; 95 % within, ms | -1.2; 10.4 | -0.3; 50.6 | +13.6; 58.4 |
| once | stated error, the middle one, ms | 5.08 | 25.20 | 25.36 |
| once | half are known within; 95 % within, ms | 145; 155 | 310; 356 | 382; 445 |
| once | `next`: 95 % within, ms; within twice the stated, % | 38; 93.4 | 397; 92.6 | 304; 92.3 |
| uneven and once | told less true: the middle one; 95 % within, ms | -1.1; 10.3 | -0.2; 50.5 | +13.7; 58.5 |
| uneven and once | stated error, the middle one, ms | 5.08 | 25.20 | 25.36 |
| uneven and once | half are known within; 95 % within, ms | 145; 155 | 310; 356 | 382; 445 |
| uneven and once | `next`: 95 % within, ms; within twice the stated, % | 38; 93.4 | 397; 92.6 | 304; 92.3 |

What the arrival alone moves, the same events told evenly and not. *Often*: one block about every 20 s late by 50 ms, 560 in all. *Card slow* and *fast*: its clock runs 100 ppm behind or ahead of the program's, and the blocks are uneven; off is then from where the event truly was on the program's clock. No event was lost or added, and no stated error changed.

| Sessions | | Events | Mean, ms | One standard deviation, ms | The most, ms | By over 1 ms |
|---|---|---:|---:|---:|---:|---:|
| uneven | Beat | 28782 | 0.09 | 0.05 | 0.29 | 0 |
| uneven | Breath in | 6675 | 0.09 | 0.05 | 0.29 | 0 |
| uneven | Breath out | 6695 | 0.09 | 0.05 | 0.28 | 0 |
| once | Beat | 28782 | 0.00 | 0.00 | 0.00 | 0 |
| once | Breath in | 6675 | 0.00 | 0.00 | 0.00 | 0 |
| once | Breath out | 6695 | 0.00 | 0.00 | 0.00 | 0 |
| uneven and once | Beat | 28782 | 0.09 | 0.05 | 0.29 | 0 |
| uneven and once | Breath in | 6675 | 0.09 | 0.05 | 0.29 | 0 |
| uneven and once | Breath out | 6695 | 0.09 | 0.05 | 0.28 | 0 |
| often | Beat | 28782 | 0.00 | 0.00 | 0.01 | 0 |
| often | Breath in | 6675 | 0.00 | 0.00 | 0.01 | 0 |
| often | Breath out | 6695 | 0.00 | 0.00 | 0.01 | 0 |
| card slow, uneven | Beat | 28782 | 0.03 | 0.00 | 0.05 | 0 |
| card slow, uneven | Breath in | 6675 | 0.04 | 0.00 | 0.09 | 0 |
| card slow, uneven | Breath out | 6695 | 0.05 | 0.00 | 0.11 | 0 |
| card fast, uneven | Beat | 28782 | 0.10 | 0.06 | 0.41 | 0 |
| card fast, uneven | Breath in | 6675 | 0.08 | 0.06 | 0.36 | 0 |
| card fast, uneven | Breath out | 6695 | 0.08 | 0.06 | 0.37 | 0 |
