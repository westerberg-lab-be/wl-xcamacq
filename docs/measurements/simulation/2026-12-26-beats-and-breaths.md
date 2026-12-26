# Simulation: how well heartbeats and breaths are found (2026-12-26)

**This is a simulation: invented waves, invented movement, random noise. No pulse clip, no breath probe, no acquisition card and no animal was
involved.** It says whether the finder does what its contract says and whether its stated errors are honest, if the simulation is right. It does not say
how well beats and breaths will be found on a real animal.

- **Made by** `tools/measure_body.py --found` at commit `a60ba7f0f3d4`, on a laptop (Apple M3 Max). All numbers are in
  [the tables](2026-12-26-beats-and-breaths-tables.md), whose sections (§) are named below.
- **What was run:** the C++ finder, `Body`, the one that will run live; not the Python reference. 20 sessions of ten minutes of each sort, a card of 2000
  samples a second, blocks of 10 ms. What the finder is and what the simulation holds: [the contract](../../contracts/beats-and-breaths.md).
- **The limits were set before any result,** in the plan, for the *standard* session. Nothing in the simulation or the settings was changed after this
  measurement. The tests' seeds (0 to 19) are those on which the settings had been chosen; the new ones (40 to 59) had not been drawn before.
- **Measured twice on this day.** First at `d6dfa51e2b75`, when a sample's time was its block's arrival; a late block then moved the beats in it, and one limit was missed. The
  samples are now placed by the card's own count. The old numbers stand beside the new under "Uneven arrival"; with even arrival nothing changed.
- **How long the finder works** is another record: [2026-12-26-body-time.md](2026-12-26-body-time.md).

## The sorts of animals

| Sort | What it does (all ASSUMED but the ranges of the rates) |
|---|---|
| standard | the heart wanders between 110 and 180 beats a minute, with one jump to 200, the breath between 28 and 50; large movement about once a minute; a drop of juice every 150 s |
| steady | one heart rate and one breath rate a session, from the same ranges; no large movement, no juice |
| rising | the heart goes evenly from 110 to 200 and the breath from 28 to 50; no large movement, no juice |
| restless | the standard session with large movement about every 12 s |

## Against the limits

**In the standard session every limit is held, whether the card's blocks arrive evenly or 0 to 5 ms late.** All 20 new sessions together, blocks even (§1):

| | Limit | Beat | Breath in | Breath out |
|---|---|---:|---:|---:|
| found, of those owed | at least 95 % | 96.7 | 98.4 | 98.4 |
| false, of those sent | at most 2 % | 0.37 | 0.34 | 0.39 |
| within 25 ms (beat), 100 ms (breath) | at least 95 % | 99.8 | 99.6 | 99.8 |
| within twice the stated error | 90 to 99 % | 94.6 | 94.8 | 91.3 |

The tests' own seeds give nearly the same (§1), and what the Python reference gave on them. **Breaths out are the closest to a limit,** 91.3 and 91.8 where 90 is needed.

**Limits missed, by the restless animal only:** six of its twelve numbers. Beats found 84.8 % and breaths 93.6 and 94.0 (limit 95); false 2.24 % of beats and 2.15 % of breaths
in (limit 2); breaths out within twice the stated error 89.7 % (limit 90). The limits were set for the standard session, so this breaks no promise, but **an animal that moves
every 12 s loses about one beat in six.** Most of that is said, not hidden: the pulse is then not measured 14.6 % of the time, mostly while eight new beats are
waited for (§5). The first measurement missed one more, breaths out with uneven blocks (89.92 %); that is mended ("Uneven arrival").

**The worst single session** (new seeds, standard): 93.5 % of beats found, 95.2 % of breaths in and 94.9 % of breaths out; at most 1.2 % false. So a single session can
lie under a limit that the 20 together hold: 2 of 20 did for beats and 1 for breaths out.

**The stated error holds over many sessions, not within one.** A sensor's delay is wrong by one amount for the whole session. In the worst one 34 % of beats, 56 % of breaths in and
9 % of breaths out lay within twice the stated error; 12 to 14 of the 20 lay outside 90 to 99 %, most of them above it.

**What is not counted as owed** (§2): the first nine events of a session, those of its last two seconds, and for breaths all from a drop of juice to the ninth after the probe is dry. The contract does not
send those. Movement excuses nothing. **Of all true events, owed or not, 96.1 % of beats, 84.9 % of breaths in and 85.1 % of breaths out were found:** with a drop of juice
every 150 s, about one breath in seven is not told.

## The rest, for each animal

New seeds. *Known* is from the true foot to the last sample that was needed; up to a block's length (10 ms here), the card's delay and the work come on top.

| | | Standard | Steady | Rising | Restless |
|---|---|---:|---:|---:|---:|
| Beat | found, % | 96.7 | 98.8 | 99.6 | 84.8 |
| | false, % | 0.37 | 0 | 0 | 2.24 |
| | 95 % of times lie within, ms | 10.4 | 10.4 | 10.2 | 11.4 |
| | known after, half and 95 %, ms | 145; 155 | 146; 156 | 144; 155 | 145; 156 |
| | the next beat foretold: 95 % lie within, ms | 38 | 36 | 32 | 51 |
| | not measured, % of the session | 3.7 | 1.9 | 1.3 | 14.6 |
| Breath in | found, % | 98.4 | 99.7 | 99.6 | 93.6 |
| | false, % | 0.34 | 0.01 | 0 | 2.15 |
| | 95 % of times lie within, ms | 51 | 48 | 50 | 55 |
| | known after, half and 95 %, ms | 310; 356 | 312; 353 | 310; 355 | 309; 355 |
| | the next one foretold: 95 % lie within, ms | 397 | 349 | 352 | 432 |
| Breath out | found, % | 98.4 | 99.7 | 99.6 | 94.0 |
| | false, % | 0.39 | 0 | 0 | 1.77 |
| | 95 % of times lie within, ms | 58 | 58 | 57 | 64 |
| | known after, half and 95 %, ms | 382; 445 | 384; 443 | 382; 447 | 381; 445 |
| | the next one foretold: 95 % lie within, ms | 304 | 249 | 253 | 332 |
| Breath | not measured, % of the session | 15.5 | 2.3 | 3.3 | 18.4 |

- **The predictions say honestly how far off they are:** 92.2 to 94.1 % lie within twice their stated error, over all sorts and kinds (§6). No limit was set for them. How far off
  they are comes mostly from the chance in the simulated heart (2 % a beat) and breath (10 % a breath), both ASSUMED. A real animal's may differ.
- **A breath out is told 13 to 15 ms late** in the middle, since the probe warms slowly (§3). The sensor's file can take that off once it is measured (`delay_out_ms`).
- **The furthest a time was off** is 99 ms for a beat and 298 for a breath: a wrong one so near a true one that it counts as found (§3).

## What the stated error stands on

**On two numbers that nobody has measured:** `delay_error_ms`, 5 ms for the clip and 25 ms for the probe, both ASSUMED. The simulated sensors are wrong by just as much as their files say, so
that the stated error holds here shows that the arithmetic is right, **not that the 5 and 25 ms are.** From the same events (§7, ARITHMETIC), within twice the stated error:

| | Beat | Breath in | Breath out |
|---|---:|---:|---:|
| as simulated | 94.6 | 94.8 | 91.3 |
| were the real sensors wrong by 1.5 times what their files say | 81.0 | 80.1 | 78.3 |
| by twice | 68.4 | 67.4 | 65.7 |
| were the delays exact, and only the noise's part stated | 70.4 | 63.5 | 28.3 |

The last line says that the noise the finder sees in the signal is not enough by itself: `delay_error_ms` has to hold the whole scatter against a trusted sensor.

## Uneven arrival

A sample's place is its number in the card's own count, and the least late blocks say where that count lies on the program's clock ([the contract](../../contracts/beats-and-breaths.md), "The card's clock").
Before, it was the arrival of its block. Tried on the new standard sessions (§8): each block late by an even chance of 0 to 5 ms (ASSUMED; no card was measured), one block about every
20 s late by 50 ms with those behind it (560 in all), and a card whose clock runs 100 ppm fast or slow, its blocks uneven too. The limits were set before the change.

| | Limit | Before, by arrival: beat / in / out | Now, by the card's count: beat / in / out |
|---|---|---:|---:|
| blocks 0 to 5 ms late: within twice the stated error, % | 90 to 99 | 93.30 / 94.59 / **89.92, missed** | 94.70 / 94.86 / 91.32 |
| the same: events moved, on average, ms | – | 2.58 / 2.59 / 2.59 | 0.09 / 0.09 / 0.09 |
| the same: the most, ms | – | 5.0 / 5.0 / 5.0 | 0.29 / 0.29 / 0.28 |
| the same: 95 % of times lie within, ms | – | 10.9 / 51.2 / 60.9 | 10.3 / 50.5 / 58.5 |
| one block 50 ms late: the most an event moved, ms | 1 | 50.0 / 50.0 / 47.1 | 0.01 / 0.01 / 0.01 |
| the same: events moved by over 25 ms | – | 58 / 8 / 11 | 0 / 0 / 0 |
| card's clock 100 ppm slow: the most an event is off, ms | 2 | not measured | 0.05 / 0.09 / 0.11 |
| card's clock 100 ppm fast: the same | 2 | not measured | 0.41 / 0.36 / 0.37 |

- With even blocks 94.62 / 94.83 / 91.35 % lie within twice the stated error, before and now. No event was lost or added in any of these, and no stated error changed.
- **The stated error holds nothing of the card's clock.** What is left, up to 0.41 ms, is small beside the 5 ms ASSUMED for the clip.
- **Not mended, since it cannot be seen here:** a delay that every block shares stays in every time until the card's file states it (`delay_ms`).
- **A sudden step** between the card's count and the program's clock (samples lost and not counted, say) is noticed after about a second, by the tests; events told before then keep their wrong times.
- **Sound is still placed by arrival** (XA-040).

## What is ASSUMED

- **The sensors' delay errors,** 5 and 25 ms (above), on which every stated error rests.
- The waves' shapes, the drift, how movement looks and how strong it is, the noise, the mains' hum, how juice cools the probe and dries.
- How often each animal moves, and that a moving animal's heart and breath go on as before.
- The finder's settings (`rise_least`, `jump`, the waits), how late a card's blocks are, and that its clock and the program's run apart by 100 ppm at most.
- The sensors' circuits: the clip's is COMPUTED from its maker's schematic of 2012, the probe's from its stated time constant.

The heart's and the breath's rates are from [the research note](../../research/2026-12-25-devices-pulse-breath.md).

## What the first real recordings must check

1. **Each sensor's delay and its whole scatter, against a trusted sensor on the same animal,** for breaths in and out apart. This sets `delay_ms`, `delay_error_ms`, `delay_out_ms` and `delay_out_error_ms`. Until then no
   stated error may be believed.
2. **The clip's and the probe's circuits,** the clip's with a flashing test light, and what happens at their end stops.
3. **The shape of a real wave,** its second wave above all: whether one beat is ever told as two.
4. **What movement, chewing, licking and juice really do** to both signals, and whether they are then "not measured" and never false beats.
5. **How often it is not measured in a real session,** and whether waiting for eight beats after each disturbance costs too much.
6. **How evenly a real card's blocks arrive,** on the rig's computer under full load, how far its clock and the computer's run apart, whether it ever loses samples without counting them, and the card's own delay.
7. **How far a real heart and breath can be foretold.**
