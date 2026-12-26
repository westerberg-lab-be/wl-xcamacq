# Simulation: how well heartbeats and breaths are found, the tables (2026-12-26)

Written by `tools/measure_body.py --found` at commit `67511441e6ca` on a laptop (Apple M3 Max). **Simulated signals: no sensor, no card and no animal.** What the numbers mean and what they cannot show: [the record](2026-12-26-beats-and-breaths.md).

C++'s `Body` on 20 sessions of 10 minutes of each sort, a card of 2000 samples a second, blocks of 10 ms. Seeds 0 to 19 are the tests', on which the settings were chosen; the new ones, 40 to 59, were drawn for the first record and for all other sorts; the unused ones, 80 to 99, after every setting was fixed.

## 1. Against the limits

All sessions of a sort together; in brackets the worst single session, and how many of the 20 would miss the limit by themselves. For the stated error the worst is the lowest; a session with more than 99 % misses too. **The limits are set for the standard session**; the other sorts are held against the same ones to compare.

| Sessions | | Limit | Beat | Breath in | Breath out |
|---|---|---|---:|---:|---:|
| standard, the tests' seeds | found, of those owed, % | at least 95 | 97.25 (94.8; 1) | 99.03 (94.5; 1) | 99.11 (94.8; 1) |
| standard, the tests' seeds | false, of those sent, % | at most 2 | 0.48 (1.2; 0) | 0.50 (1.9; 0) | 0.39 (0.8; 0) |
| standard, the tests' seeds | within 25 ms (beat), 100 ms (breath), % | at least 95 | 99.74 (99.2; 0) | 99.66 (99.1; 0) | 99.46 (98.9; 0) |
| standard, the tests' seeds | within twice the stated error, % | 90 to 99 | 94.10 (34.9; 14) | 94.69 (54.9; 12) | 91.67 (10.5; 12) |
| standard, new seeds | found, of those owed, % | at least 95 | 97.68 (95.3; 0) | 99.17 (96.3; 0) | 99.17 (97.0; 0) |
| standard, new seeds | false, of those sent, % | at most 2 | 0.38 (0.8; 0) | 0.35 (0.8; 0) | 0.36 (1.1; 0) |
| standard, new seeds | within 25 ms (beat), 100 ms (breath), % | at least 95 | 99.77 (99.4; 0) | 99.62 (98.9; 0) | 99.75 (99.2; 0) |
| standard, new seeds | within twice the stated error, % | 90 to 99 | 94.62 (33.8; 13) | 94.83 (56.9; 12) | 91.40 (9.6; 14) |
| standard, unused seeds | found, of those owed, % | at least 95 | 97.47 (95.5; 0) | 99.37 (96.7; 0) | 99.44 (96.7; 0) |
| standard, unused seeds | false, of those sent, % | at most 2 | 0.33 (1.0; 0) | 0.27 (1.3; 0) | 0.27 (1.6; 0) |
| standard, unused seeds | within 25 ms (beat), 100 ms (breath), % | at least 95 | 99.78 (99.0; 0) | 99.62 (98.4; 0) | 99.79 (99.2; 0) |
| standard, unused seeds | within twice the stated error, % | 90 to 99 | 94.72 (36.4; 16) | 95.02 (56.5; 15) | 91.41 (9.2; 14) |
| steady | found, of those owed, % | at least 95 | 99.32 (97.5; 0) | 99.78 (98.1; 0) | 99.77 (97.8; 0) |
| steady | false, of those sent, % | at most 2 | 0.00 (0.0; 0) | 0.01 (0.3; 0) | 0.00 (0.0; 0) |
| steady | within 25 ms (beat), 100 ms (breath), % | at least 95 | 100.00 (100.0; 0) | 99.99 (99.7; 0) | 100.00 (100.0; 0) |
| steady | within twice the stated error, % | 90 to 99 | 93.96 (36.3; 15) | 96.36 (65.6; 18) | 90.89 (9.3; 17) |
| rising | found, of those owed, % | at least 95 | 99.77 (99.1; 0) | 99.78 (97.9; 0) | 99.75 (97.6; 0) |
| rising | false, of those sent, % | at most 2 | 0.00 (0.0; 0) | 0.00 (0.0; 0) | 0.00 (0.0; 0) |
| rising | within 25 ms (beat), 100 ms (breath), % | at least 95 | 100.00 (100.0; 0) | 99.99 (99.7; 0) | 100.00 (100.0; 0) |
| rising | within twice the stated error, % | 90 to 99 | 95.09 (34.2; 17) | 95.42 (60.1; 17) | 91.62 (7.8; 17) |
| restless | found, of those owed, % | at least 95 | **MISSED** 87.81 (83.3; 20) | 96.47 (90.7; 3) | 96.98 (91.9; 3) |
| restless | false, of those sent, % | at most 2 | **MISSED** 2.24 (3.2; 13) | **MISSED** 2.24 (4.7; 12) | 1.77 (2.7; 7) |
| restless | within 25 ms (beat), 100 ms (breath), % | at least 95 | 98.58 (97.9; 0) | 97.75 (95.6; 0) | 98.37 (96.4; 0) |
| restless | within twice the stated error, % | 90 to 99 | 92.45 (35.3; 3) | 92.88 (56.2; 3) | **MISSED** 89.52 (14.3; 3) |

**Missed, in this section or section 8:**

- restless, beat: found, of those owed 87.81 % (limit at least 95 %)
- restless, beat: false, of those sent 2.24 % (limit at most 2 %)
- restless, breath in: false, of those sent 2.24 % (limit at most 2 %)
- restless, breath out: within twice the stated error 89.52 % (limit 90 to 99 %)

## 2. How many there were, and what is not owed

| Sessions | | Beat | Breath in | Breath out |
|---|---|---:|---:|---:|
| standard, the tests' seeds | true events | 29410 | 7821 | 7819 |
| standard, the tests' seeds | of them owed | 29135 | 6617 | 6605 |
| standard, the tests' seeds | found, of ALL true ones, %; worst session | 96.6; 94.2 | 94.1; 90.3 | 94.8; 91.3 |
| standard, the tests' seeds | sent; of them false | 28554; 136 | 7396; 37 | 7439; 29 |
| standard, new seeds | true events | 29832 | 7837 | 7836 |
| standard, new seeds | of them owed | 29550 | 6622 | 6620 |
| standard, new seeds | found, of ALL true ones, %; worst session | 97.1; 94.7 | 94.7; 91.9 | 95.3; 93.4 |
| standard, new seeds | sent; of them false | 29063; 109 | 7447; 26 | 7496; 27 |
| standard, unused seeds | true events | 29388 | 7847 | 7848 |
| standard, unused seeds | of them owed | 29104 | 6639 | 6638 |
| standard, unused seeds | found, of ALL true ones, %; worst session | 96.8; 94.8 | 94.5; 91.2 | 95.2; 91.8 |
| standard, unused seeds | sent; of them false | 28553; 95 | 7437; 20 | 7490; 20 |
| steady | true events | 28646 | 7982 | 7983 |
| steady | of them owed | 28370 | 7775 | 7779 |
| steady | found, of ALL true ones, %; worst session | 98.7; 96.7 | 97.8; 96.4 | 97.8; 96.2 |
| steady | sent; of them false | 28260; 0 | 7809; 1 | 7808; 0 |
| rising | true events | 30968 | 7802 | 7797 |
| rising | of them owed | 30658 | 7591 | 7584 |
| rising | found, of ALL true ones, %; worst session | 99.1; 98.5 | 97.7; 95.7 | 97.8; 95.6 |
| rising | sent; of them false | 30701; 0 | 7624; 0 | 7629; 0 |
| restless | true events | 29832 | 7837 | 7836 |
| restless | of them owed | 29550 | 6622 | 6620 |
| restless | found, of ALL true ones, %; worst session | 87.3; 82.8 | 91.5; 87.6 | 92.6; 88.9 |
| restless | sent; of them false | 26638; 598 | 7331; 164 | 7384; 131 |

## 3. How far off, and what is said of it

Told less true, ms. The sensors' own error, which is most of it, is in it.

| Sessions | | Beat | Breath in | Breath out |
|---|---|---:|---:|---:|
| standard, the tests' seeds | the middle one | -1.2 | -0.8 | +13.2 |
| standard, the tests' seeds | 95 % lie within | 10.5 | 50.9 | 58.3 |
| standard, the tests' seeds | the furthest | 99 | 300 | 297 |
| standard, the tests' seeds | stated error, the middle one | 5.1 | 25.2 | 25.4 |
| standard, new seeds | the middle one | -1.2 | -0.2 | +13.7 |
| standard, new seeds | 95 % lie within | 10.4 | 50.6 | 58.1 |
| standard, new seeds | the furthest | 99 | 286 | 298 |
| standard, new seeds | stated error, the middle one | 5.1 | 25.2 | 25.4 |
| standard, unused seeds | the middle one | -1.2 | -0.4 | +13.6 |
| standard, unused seeds | 95 % lie within | 10.3 | 50.3 | 58.1 |
| standard, unused seeds | the furthest | 100 | 290 | 296 |
| standard, unused seeds | stated error, the middle one | 5.1 | 25.2 | 25.4 |
| steady | the middle one | -1.3 | +0.5 | +14.8 |
| steady | 95 % lie within | 10.4 | 48.3 | 57.9 |
| steady | the furthest | 18 | 145 | 84 |
| steady | stated error, the middle one | 5.1 | 25.2 | 25.3 |
| rising | the middle one | -1.1 | -0.8 | +13.6 |
| rising | 95 % lie within | 10.2 | 49.8 | 57.3 |
| rising | the furthest | 25 | 115 | 87 |
| rising | stated error, the middle one | 5.1 | 25.2 | 25.3 |
| restless | the middle one | -1.3 | -1.0 | +13.5 |
| restless | 95 % lie within | 11.4 | 55.1 | 64.0 |
| restless | the furthest | 100 | 299 | 300 |
| restless | stated error, the middle one | 5.1 | 25.3 | 25.5 |

## 4. When it is known

From the true foot to the arrival of the last sample that was needed, ms, the simulated sensor's own delay included. Not in it: up to a block's length (10 ms here), the card's own delay, and the work.

| Sessions | | Beat | Breath in | Breath out |
|---|---|---:|---:|---:|
| standard, the tests' seeds | half are known within; 95 % within | 145; 155 | 310; 356 | 383; 449 |
| standard, new seeds | half are known within; 95 % within | 145; 155 | 310; 356 | 382; 446 |
| standard, unused seeds | half are known within; 95 % within | 145; 155 | 310; 354 | 382; 446 |
| steady | half are known within; 95 % within | 146; 156 | 312; 353 | 384; 443 |
| rising | half are known within; 95 % within | 144; 155 | 310; 355 | 382; 447 |
| restless | half are known within; 95 % within | 145; 156 | 309; 356 | 381; 447 |

## 5. Not measured

Of the whole session, %, all sessions of a sort together, by the reason said. The breath's is one for both starts.

| Sessions | Sensor | Not measured (worst session) | card | sentinel | no_barcode | flat | clipped | unsteady | starting |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| standard, the tests' seeds | pulse | 3.1 (5.3) | 0.0 | 0.0 | 0.0 | 0.3 | 0.0 | 0.1 | 2.6 |
| standard, the tests' seeds | breath | 5.7 (9.7) | 0.0 | 0.0 | 0.0 | 0.1 | 0.0 | 1.2 | 4.4 |
| standard, new seeds | pulse | 2.7 (4.8) | 0.0 | 0.0 | 0.0 | 0.3 | 0.0 | 0.1 | 2.4 |
| standard, new seeds | breath | 5.2 (7.5) | 0.0 | 0.0 | 0.0 | 0.1 | 0.0 | 1.1 | 4.1 |
| standard, unused seeds | pulse | 3.0 (5.3) | 0.0 | 0.0 | 0.0 | 0.4 | 0.0 | 0.1 | 2.6 |
| standard, unused seeds | breath | 5.5 (8.9) | 0.0 | 0.0 | 0.0 | 0.1 | 0.0 | 1.1 | 4.3 |
| steady | pulse | 1.3 (3.0) | 0.0 | 0.0 | 0.0 | 0.1 | 0.0 | 0.0 | 1.2 |
| steady | breath | 2.3 (3.8) | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 2.3 |
| rising | pulse | 1.1 (1.8) | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 1.1 |
| rising | breath | 3.1 (6.1) | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 | 3.1 |
| restless | pulse | 11.5 (17.5) | 0.0 | 0.0 | 0.0 | 1.7 | 0.0 | 0.5 | 9.2 |
| restless | breath | 7.1 (10.9) | 0.0 | 0.0 | 0.0 | 0.2 | 0.0 | 1.2 | 5.7 |

## 6. The next one, foretold

`next`: the first foot still to come when an event is found, against the nearest true one. `at(0.5)`: the moment half way between two feet, asked for when an event is found; it is not given for breaths out.

| Sessions | | Beat | Breath in | Breath out |
|---|---|---:|---:|---:|
| standard, the tests' seeds | `next`: 95 % lie within, ms | 38 | 394 | 305 |
| standard, the tests' seeds | its stated error, the middle one, ms | 17 | 183 | 142 |
| standard, the tests' seeds | within twice the stated error, %; worst session | 93.4; 88.4 | 92.6; 90.7 | 92.8; 89.4 |
| standard, the tests' seeds | `at(0.5)`: 95 % lie within, ms; within twice the stated, % | 46; 93.4 | 203; 92.7 | – |
| standard, new seeds | `next`: 95 % lie within, ms | 38 | 401 | 308 |
| standard, new seeds | its stated error, the middle one, ms | 17 | 183 | 142 |
| standard, new seeds | within twice the stated error, %; worst session | 93.4; 89.0 | 92.5; 90.8 | 92.5; 90.5 |
| standard, new seeds | `at(0.5)`: 95 % lie within, ms; within twice the stated, % | 46; 93.3 | 208; 92.3 | – |
| standard, unused seeds | `next`: 95 % lie within, ms | 38 | 388 | 309 |
| standard, unused seeds | its stated error, the middle one, ms | 18 | 185 | 142 |
| standard, unused seeds | within twice the stated error, %; worst session | 93.2; 88.7 | 92.6; 90.5 | 92.5; 90.4 |
| standard, unused seeds | `at(0.5)`: 95 % lie within, ms; within twice the stated, % | 46; 93.5 | 200; 92.8 | – |
| steady | `next`: 95 % lie within, ms | 36 | 348 | 249 |
| steady | its stated error, the middle one, ms | 17 | 160 | 114 |
| steady | within twice the stated error, %; worst session | 93.6; 86.9 | 92.3; 90.7 | 92.3; 88.5 |
| steady | `at(0.5)`: 95 % lie within, ms; within twice the stated, % | 39; 94.2 | 178; 92.5 | – |
| rising | `next`: 95 % lie within, ms | 32 | 352 | 253 |
| rising | its stated error, the middle one, ms | 15 | 166 | 117 |
| rising | within twice the stated error, %; worst session | 94.1; 87.6 | 92.2; 90.5 | 92.6; 88.6 |
| rising | `at(0.5)`: 95 % lie within, ms; within twice the stated, % | 38; 94.6 | 180; 92.6 | – |
| restless | `next`: 95 % lie within, ms | 52 | 437 | 335 |
| restless | its stated error, the middle one, ms | 19 | 200 | 154 |
| restless | within twice the stated error, %; worst session | 92.7; 88.6 | 92.8; 90.5 | 92.8; 89.5 |
| restless | `at(0.5)`: 95 % lie within, ms; within twice the stated, % | 63; 92.5 | 240; 91.9 | – |

## 7. What the stated error stands on

Within twice the stated error, %, worked out from the same events (ARITHMETIC): the simulated sensors' delays are wrong by as much as their files say (5 ms and 25 ms, one standard deviation, both ASSUMED).

| Sessions | | Beat | Breath in | Breath out |
|---|---|---:|---:|---:|
| standard, new seeds | as simulated | 94.6 | 94.8 | 91.4 |
| standard, new seeds | were the delays exact, with the same stated error | 99.4 | 99.4 | 99.5 |
| standard, new seeds | were they exact, and only the noise's part stated | 70.4 | 63.4 | 28.9 |
| standard, new seeds | were they wrong by 1.5 times what the files say | 81.0 | 80.1 | 78.2 |
| standard, new seeds | by twice what the files say | 68.4 | 67.4 | 65.8 |

## 8. Blocks that arrive unevenly

The new standard sessions again. *Uneven*: each block late by an even chance of 0 to 5 ms (ASSUMED). *Once*: one block of the session late by 50 ms, and those behind it at the same moment. The samples are placed by the card's own count, which the least late blocks tie to the program's clock.

| Sessions | | Limit | Beat | Breath in | Breath out |
|---|---|---|---:|---:|---:|
| even | found, of those owed, % | at least 95 | 97.68 (95.3; 0) | 99.17 (96.3; 0) | 99.17 (97.0; 0) |
| even | false, of those sent, % | at most 2 | 0.38 (0.8; 0) | 0.35 (0.8; 0) | 0.36 (1.1; 0) |
| even | within 25 ms (beat), 100 ms (breath), % | at least 95 | 99.77 (99.4; 0) | 99.62 (98.9; 0) | 99.75 (99.2; 0) |
| even | within twice the stated error, % | 90 to 99 | 94.62 (33.8; 13) | 94.83 (56.9; 12) | 91.40 (9.6; 14) |
| uneven | found, of those owed, % | at least 95 | 97.68 (95.3; 0) | 99.17 (96.3; 0) | 99.17 (97.0; 0) |
| uneven | false, of those sent, % | at most 2 | 0.38 (0.8; 0) | 0.35 (0.8; 0) | 0.36 (1.1; 0) |
| uneven | within 25 ms (beat), 100 ms (breath), % | at least 95 | 99.77 (99.4; 0) | 99.62 (98.9; 0) | 99.75 (99.2; 0) |
| uneven | within twice the stated error, % | 90 to 99 | 94.70 (36.3; 13) | 94.87 (58.0; 12) | 91.38 (9.6; 14) |
| once | found, of those owed, % | at least 95 | 97.68 (95.3; 0) | 99.17 (96.3; 0) | 99.17 (97.0; 0) |
| once | false, of those sent, % | at most 2 | 0.38 (0.8; 0) | 0.35 (0.8; 0) | 0.36 (1.1; 0) |
| once | within 25 ms (beat), 100 ms (breath), % | at least 95 | 99.77 (99.4; 0) | 99.62 (98.9; 0) | 99.75 (99.2; 0) |
| once | within twice the stated error, % | 90 to 99 | 94.62 (33.8; 13) | 94.83 (56.9; 12) | 91.40 (9.6; 14) |
| uneven and once | found, of those owed, % | at least 95 | 97.68 (95.3; 0) | 99.17 (96.3; 0) | 99.17 (97.0; 0) |
| uneven and once | false, of those sent, % | at most 2 | 0.38 (0.8; 0) | 0.35 (0.8; 0) | 0.36 (1.1; 0) |
| uneven and once | within 25 ms (beat), 100 ms (breath), % | at least 95 | 99.77 (99.4; 0) | 99.62 (98.9; 0) | 99.75 (99.2; 0) |
| uneven and once | within twice the stated error, % | 90 to 99 | 94.70 (36.3; 13) | 94.87 (58.0; 12) | 91.38 (9.6; 14) |

| Sessions | | Beat | Breath in | Breath out |
|---|---|---:|---:|---:|
| even | told less true: the middle one; 95 % within, ms | -1.2; 10.4 | -0.2; 50.6 | +13.7; 58.1 |
| even | stated error, the middle one, ms | 5.09 | 25.20 | 25.36 |
| even | half are known within; 95 % within, ms | 145; 155 | 310; 356 | 382; 446 |
| even | `next`: 95 % within, ms; within twice the stated, % | 38; 93.4 | 401; 92.5 | 308; 92.5 |
| uneven | told less true: the middle one; 95 % within, ms | -1.1; 10.3 | -0.2; 50.5 | +13.7; 58.2 |
| uneven | stated error, the middle one, ms | 5.09 | 25.20 | 25.36 |
| uneven | half are known within; 95 % within, ms | 145; 155 | 310; 356 | 383; 446 |
| uneven | `next`: 95 % within, ms; within twice the stated, % | 38; 93.4 | 401; 92.5 | 308; 92.5 |
| once | told less true: the middle one; 95 % within, ms | -1.2; 10.4 | -0.2; 50.6 | +13.7; 58.1 |
| once | stated error, the middle one, ms | 5.09 | 25.20 | 25.36 |
| once | half are known within; 95 % within, ms | 145; 155 | 310; 356 | 382; 446 |
| once | `next`: 95 % within, ms; within twice the stated, % | 38; 93.4 | 401; 92.5 | 308; 92.5 |
| uneven and once | told less true: the middle one; 95 % within, ms | -1.1; 10.3 | -0.2; 50.5 | +13.7; 58.2 |
| uneven and once | stated error, the middle one, ms | 5.09 | 25.20 | 25.36 |
| uneven and once | half are known within; 95 % within, ms | 145; 155 | 310; 356 | 383; 446 |
| uneven and once | `next`: 95 % within, ms; within twice the stated, % | 38; 93.4 | 401; 92.5 | 308; 92.5 |

What the arrival alone moves, the same events told evenly and not. *Often*: one block about every 20 s late by 50 ms, 560 in all. *Card slow* and *fast*: its clock runs 100 ppm behind or ahead of the program's, and the blocks are uneven; off is then from where the event truly was on the program's clock. No event was lost or added, and no stated error changed.

| Sessions | | Events | Mean, ms | One standard deviation, ms | The most, ms | By over 1 ms |
|---|---|---:|---:|---:|---:|---:|
| uneven | Beat | 29063 | 0.09 | 0.05 | 0.29 | 0 |
| uneven | Breath in | 7447 | 0.09 | 0.05 | 0.29 | 0 |
| uneven | Breath out | 7496 | 0.09 | 0.05 | 0.28 | 0 |
| once | Beat | 29063 | 0.00 | 0.00 | 0.00 | 0 |
| once | Breath in | 7447 | 0.00 | 0.00 | 0.00 | 0 |
| once | Breath out | 7496 | 0.00 | 0.00 | 0.00 | 0 |
| uneven and once | Beat | 29063 | 0.09 | 0.05 | 0.29 | 0 |
| uneven and once | Breath in | 7447 | 0.09 | 0.05 | 0.29 | 0 |
| uneven and once | Breath out | 7496 | 0.09 | 0.05 | 0.28 | 0 |
| often | Beat | 29063 | 0.00 | 0.00 | 0.01 | 0 |
| often | Breath in | 7447 | 0.00 | 0.00 | 0.01 | 0 |
| often | Breath out | 7496 | 0.00 | 0.00 | 0.01 | 0 |
| card slow, uneven | Beat | 29063 | 0.03 | 0.00 | 0.05 | 0 |
| card slow, uneven | Breath in | 7447 | 0.04 | 0.00 | 0.09 | 0 |
| card slow, uneven | Breath out | 7496 | 0.05 | 0.00 | 0.11 | 0 |
| card fast, uneven | Beat | 29063 | 0.10 | 0.06 | 0.41 | 0 |
| card fast, uneven | Breath in | 7447 | 0.08 | 0.06 | 0.38 | 0 |
| card fast, uneven | Breath out | 7496 | 0.08 | 0.06 | 0.37 | 0 |

## 9. After a short break

What is sent first after a break of at most 30 s (`after_break`, 8 keeps nothing), the same sessions each time: the restless ones of seeds 40 to 79, and the standard one of seeds 40 to 59 with a drop of juice on the probe every so often. The tests' settings send beats from the 4th and breaths from the 2nd, breath from 15 a minute. Found and foretold are of ALL true ones; false is of those sent; measured is of the session.

| Sessions | Sent | | Found, % | False, % | Measured, % | With a `next`, % |
|---|---|---|---:|---:|---:|---:|
| restless | from the eighth, breath from 10 a minute | Beat | 84.8 | 2.11 | 85.8 | 81.4 |
| restless | from the eighth, breath from 10 a minute | Breath in | 81.3 | 2.07 | 81.8 | 77.3 |
| restless | from the eighth, breath from 10 a minute | Breath out | 81.8 | 1.56 | 81.8 | 77.4 |
| restless | from the eighth | Beat | 84.8 | 2.11 | 85.8 | 81.4 |
| restless | from the eighth | Breath in | 82.5 | 2.09 | 83.1 | 78.6 |
| restless | from the eighth | Breath out | 83.0 | 1.56 | 83.1 | 78.7 |
| restless | from the fourth | Beat | 87.9 | 2.14 | 89.1 | 87.1 |
| restless | from the fourth | Breath in | 89.1 | 2.11 | 90.2 | 89.2 |
| restless | from the fourth | Breath out | 90.1 | 1.54 | 90.2 | 89.7 |
| restless | from the third | Beat | 88.9 | 2.21 | 90.2 | 88.3 |
| restless | from the third | Breath in | 90.4 | 2.09 | 91.5 | 90.6 |
| restless | from the third | Breath out | 91.5 | 1.54 | 91.5 | 91.1 |
| restless | from the second | Beat | 90.6 | 2.43 | 92.2 | 90.8 |
| restless | from the second | Breath in | 92.0 | 2.11 | 93.4 | 92.5 |
| restless | from the second | Breath out | 93.2 | 1.55 | 93.4 | 93.1 |
| juice every 40 s | from the eighth, breath from 10 a minute | Breath in | 55.0 | 0.35 | 53.9 | 42.2 |
| juice every 40 s | from the eighth, breath from 10 a minute | Breath out | 55.7 | 0.32 | 53.9 | 42.1 |
| juice every 40 s | from the eighth | Breath in | 59.2 | 0.30 | 58.1 | 46.0 |
| juice every 40 s | from the eighth | Breath out | 59.8 | 0.32 | 58.1 | 46.3 |
| juice every 40 s | from the second | Breath in | 87.7 | 0.38 | 87.9 | 86.5 |
| juice every 40 s | from the second | Breath out | 89.8 | 0.33 | 87.9 | 88.6 |
| juice every 20 s | from the eighth, breath from 10 a minute | Breath in | 14.2 | 0.45 | 12.4 | 2.2 |
| juice every 20 s | from the eighth, breath from 10 a minute | Breath out | 15.3 | 0.33 | 12.4 | 2.2 |
| juice every 20 s | from the eighth | Breath in | 22.5 | 0.45 | 20.4 | 4.0 |
| juice every 20 s | from the eighth | Breath out | 23.6 | 0.43 | 20.4 | 4.2 |
| juice every 20 s | from the second | Breath in | 77.7 | 0.41 | 78.0 | 76.1 |
| juice every 20 s | from the second | Breath out | 82.1 | 0.42 | 78.0 | 80.4 |
| juice every 10 s | from the eighth, breath from 10 a minute | Breath in | 2.0 | 0.64 | 1.9 | 1.1 |
| juice every 10 s | from the eighth, breath from 10 a minute | Breath out | 2.1 | 0.62 | 1.9 | 1.1 |
| juice every 10 s | from the eighth | Breath in | 2.0 | 0.63 | 1.9 | 1.1 |
| juice every 10 s | from the eighth | Breath out | 2.1 | 0.61 | 1.9 | 1.2 |
| juice every 10 s | from the second | Breath in | 30.9 | 0.53 | 30.8 | 30.2 |
| juice every 10 s | from the second | Breath out | 34.4 | 0.48 | 30.8 | 33.7 |
| juice every 5 s | from the eighth, breath from 10 a minute | Breath in | 12.4 | 53.48 | 80.9 | 23.9 |
| juice every 5 s | from the eighth, breath from 10 a minute | Breath out | 12.0 | 54.40 | 80.9 | 23.7 |
| juice every 5 s | from the eighth | Breath in | 1.7 | 0.00 | 1.6 | 0.8 |
| juice every 5 s | from the eighth | Breath out | 1.7 | 1.47 | 1.6 | 0.8 |
| juice every 5 s | from the second | Breath in | 4.5 | 0.85 | 4.2 | 3.6 |
| juice every 5 s | from the second | Breath out | 5.5 | 0.92 | 4.2 | 4.6 |
