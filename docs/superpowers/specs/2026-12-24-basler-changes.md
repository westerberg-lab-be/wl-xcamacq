# What the Basler cameras change in the design

Status: **DRAFT, 2026-12-24, not yet seen by the PI.** It changes §3.1 to §3.3, §3.5 and §12 of
`2026-12-16-wl-xcamacq-design.md`; everything else there stands. **Nothing is ordered.** The camera is the PI's
**tentative** choice of 2026-12-23. No number here is a measurement of our system.

Marks: **MAKER**, read in Basler's product documentation on 2026-12-23. **COMPUTED**, our arithmetic. **ASSUMED** and
**UNVERIFIED** as in the design.

## 1. The camera (replaces §3.1's table)
Four **Basler a2A2464-115g5mBAS** a rig: mono, 2448 x 2048 pixels of 3.45 µm, global shutter, on 5G Ethernet.
- **Why:** its sensor catches about 35 % of the light at 940 nm (COMPUTED from two maker figures; no single measured
  figure was found). The Blackfly S sensors first considered catch about 7 %, by another maker's measured curves.
- **The rule "same maker as the eye cameras" still holds:** the eye cameras are tentatively Basler's too.
- **Each needs its own 12 to 24 V**, about 5.2 W; it takes no power over the network cable (MAKER). Four draw about
  21 W, more than the 18 W the eye box design counted.

## 2. Picture size: about 2.3 megapixels, in a shape we choose
| Picture, 8 bits, 100/s | On the wire (COMPUTED) | Through a 2.5G port |
|---|---|---|
| 1920 x 1200 | 1.9 Gb/s | fits |
| 1200 x 1920, upright | 1.9 Gb/s | fits |
| 2448 x 2048, the whole sensor | 4.0 Gb/s | does not: about 60/s at most |

- **Face views: 1920 x 1200. Body views: 1200 x 1920, upright.** §3.1 asks for the whole body down to the feet. Lying,
  the picture is about 39 cm high with an 8.5 mm lens at 80 cm; upright it is about 62 cm high and 39 cm wide (COMPUTED;
  the distance is ASSUMED). The camera does not have to be turned: the sensor has the rows.
- **If 39 cm is too narrow for the arms,** the choices are the whole sensor at about 60/s, or a larger switch. The mock-up
  tells.
- Pose shrinks the picture anyway: on the one card timed, four cameras at 100/s fit only at 640 x 400
  (`docs/measurements/linux-nvidia/2026-12-24-pose-summary.md`). The recorded video keeps the full size.

## 3. The link (replaces the card in §3.5's slot 2)
Four cameras, one fanless switch in the booth, one 10G fiber, one network card in the camera PC.
- **The cameras run at 2.5G, not 5G.** All four send at once. At 2.5G each the fiber empties the switch as fast as it
  fills, and about 45 KB waits (COMPUTED, by a small simulation). At 5G it would be 4.7 MB, and pictures would be lost.
- **The switch's memory is below the maker's advice.** Basler advises more than 512 KB a port; the switch in view has 1.5 MB
  for ten ports, about 150 KB each. The arithmetic says this is enough at 2.5G. Only the bench can show it, so
  **the bench test is four cameras for four hours with no picture lost**, before a second rig's switches are bought.
- **Settings, from the maker:** packets of about 9000 bytes; larger receive and send queues on the card; lost packets asked
  for again. Packets asked for again are counted and shown.
- **Unproven:** the switch's electrical noise beside neural recording. Its power brick stays outside the booth if the lead
  reaches.

## 4. What each picture carries (settles §3.3's "needed of each camera")
The camera attaches these to each picture (MAKER; UNVERIFIED on a real one):
- its frame number, set to the long form: the short one starts over every 11 minutes at 100/s;
- the time, set to the start of the exposure, on the camera's own clock;
- **a count of the trigger edges it was given**, so a trigger it ignored shows as a jump;
- **the state of its input lines when it was triggered**, which gives the barcode;
- the exposure and gain it used.

**Wiring:** the trigger on the isolated input, which needs more than 5 mA; the barcode on one of the two other lines, which
take 0 to 24 V and read high above 2.0 V (MAKER). The eye box drives both.

**A finer time, if the eye box can log it** (wl-sync's idea, 2026-12-24): each behavior trigger is every 10th eye pulse, and
the sync box stamps each left-eye exposure. If the eye box logs which pulse each behavior trigger was, a picture's time
comes from that, and the barcode checks it. It holds only while the left eye camera runs. Asked of the eye tracker.

## 5. Lenses, filters, lamps (paper only; a cardboard mock-up comes first)
- **Lenses:** 8.5 mm for the body at 80 cm, 16 mm for the face at 40 cm; both distances are ASSUMED. A 940 nm filter on each.
- **Exposure: 1 ms, not 2.** Reaching macaques move the wrist at about 0.9 to 1.2 m/s (doi 10.3389/fpsyg.2013.00114): 3 to 4
  pixels of blur in the body view at 1 ms, twice that at 2 ms (COMPUTED).
- **Two lamps, one a side**, each four LEDs at 940 nm, 1.5 A, **flashed with the exposure**: 1 ms, 100 times a second.
- **Why they must flash, and cannot fail on:** worst case at the animal's eyes, with the eye lamp's planned 70 W/m²
  (COMPUTED; the limit is about 90, from §3.2):

  | Behavior lamps | They add | Sum with the eye lamp |
  |---|---|---|
  | flashing as planned | 4 W/m² | 74 |
  | stuck on, held to 15 % by the electronics | 6 W/m² | 76 |
  | stuck on, no such limit | 40 W/m² | **110, over** |

- **So a limit in the electronics is part of the lamp, not an option.** It holds the lamp's on-time to 15 % whatever its input
  does, with no program in the way.
- **WELFARE.** This changes §3.2's "on while a session runs" and the eye box design, which leaves flashing out. The lamps are
  the eye tracker's welfare item 2: the PI decides the change, and approves the measured light before any animal.

## 6. The program
The maker's library is closed, and the PI decided on 2026-12-23 to keep the code that calls it private. This repository keeps
only the way in; without the private part it builds and tests on simulated cameras. The plan for that goes to the PI
separately.

## 7. What replaces §12's camera risks
| Risk | Settled by |
|---|---|
| Pictures lost in the switch | the four-hour bench test, §3 |
| Too little light on dark fur: signal to noise about 13 on the face, 15 on the body (COMPUTED) | one lamp and one camera; the driver is built for 3 A and set to 1.5 |
| One lamp a side does not cover both face and feet | the mock-up, then one lamp |
| The face lens keeps only about 17 mm sharp at f/4 (COMPUTED) | the mock-up, and the first pictures |
| No report was found of this camera working or failing | one camera first |

## 8. For the PI, once the mock-up is planned
1. The lamps flash with the exposure, with the limit in the electronics (welfare).
2. The body views upright, 39 cm wide and 62 cm high.
