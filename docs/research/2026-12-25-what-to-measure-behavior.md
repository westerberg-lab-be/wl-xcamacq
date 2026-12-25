<!-- A literature search of 2026-12-25 by an agent, kept as it wrote it. Mostly abstracts were read. Twelve of its main papers were opened again by a second reader the same day (abstracts). Recommendations here are not decisions: those are in docs/decisions.md. -->
# Behavior: what else can be read from the eyes, face, hands, body and voice

Date: 2026-12-25. "Inferred" marks my own judgment for this rig. Unless marked "excerpts", I read only the abstract.

## Main findings

1. **Almost nothing here needs new equipment.** The gain comes from labeling the right points and saving unsmoothed eye data.
2. **Face and body movement is worth recording even though visual cortex mostly ignores it.** Movement added very little in V1 to V3 (Talluri 2023) but explained as much as the task did in prefrontal cortex (Tremblay 2023). Either way, the analysis needs it as a control.
3. **No single sign is a clean readout of a brain chemical or a feeling.** Blink rate is not a dopamine meter, and pupil size is not specific to the locus coeruleus.

## Ranked candidates

**1. Eye-state set: microsaccades, pupil, saccade speed, eyelid closure.** In macaques, a slow drift in V4 and prefrontal activity tracked pupil size and microsaccade rate (Johnston 2022) and the animals' slowly changing tendency to respond (Cowley 2020). Locus coeruleus activity precedes pupil changes, but so does activity in the colliculi and cingulate cortex, less reliably at some sites (Joshi 2016).
- *Microsaccades.* Their direction follows covert attention, and this bias depends on the superior colliculus (Hafed 2013). They mark attention but are not needed for its neural effect (Yu 2022, two macaques).
- *Accuracy.* A video tracker and an implanted coil jointly found 90 to 93% of fixational saccades in two macaques. The video tracker missed 0.5 to 3.5% of those the coil found, but was about three times noisier and overstated peak speed (Kimmel 2012, excerpts).

**2. Fixation position within the window, as a neural control.** Ignoring small eye movements misses more than half of the stimulus-driven variance in V1 and biases correlations between neurons (McFarland 2016). Drift also responds to the stimulus itself, within about 60 ms (Malevich 2020, three macaques). Main risk: pupil changes imitate drift, by 0.23°/mm horizontally and 0.62°/mm vertically in one head-mounted tracker, though this can be corrected (Eggert 2026). Inferred: record a short calibration with changing screen brightness.

**3. Whole-face state, including ears, brow, nose and jaw.** From 18 facial features of two macaques, a model found four hidden states that predicted reaction time and, without being trained on it, task outcome. No single feature, pupil included, separated all the states (Tlaie 2025, excerpts). Automatic coding of facial action units in head-fixed macaques reached 81% (upper face) and 69% (lower face) on new video of the same animal, and 75% and 43% on a new rhesus, though 81% and 90% on another macaque species; chance was 33% (Morozov 2021, excerpts). Plan on labels for each animal.

**4. Motion energy and movement components, all cameras.** The cheapest full record of fidgeting. In two macaques and 900 units, adding movement raised mean explained variance in V1 to V3 only from 9.67% to 9.8%, largely through movements that changed the retinal image (Talluri 2023, excerpts). Running effects in marmoset V1 were also small (Liska 2024). In macaque prefrontal cortex, uninstructed movements explained as much variance as task variables, although decision signals stayed decodable (Tremblay 2023). Contrast mice, where movement dominates cortex-wide activity (Musall 2019).

**5. Drowsiness score.** In macaque medial prefrontal cortex (249 cells), 28% of cells rose from 3.1 to 10.2 spikes/s on average with eye closure and 6% fell (Gabbott 2013). Unmarked drowsiness could therefore pass for a task effect. In humans, the share of time with lids closed tracked vigilance performance (r = 0.68; Jackson 2016, 12 drivers), blinks slowed (Johns 2021), and saccades became frequent, then slow, before the pupil shrank (Umemoto 2023). Inferred: combine lid closure, slow eye movement, pupil and missed trials, and check against the neural recordings.

**6. Movement vigor: saccade speed, reaction time, joystick and lever speed.** Three of four macaques made faster saccades on rewarded trials; one did not (Kawagoe 2004). Peak speed also correlated with decision confidence (Seideman 2018; abstract names no species). Correct for saccade size.

**7. Anticipatory licking, plus mouth and tongue movement.** Licking before reward tracked relative reward size in macaques (Saez 2017) and depended on the superior colliculus after V1 lesions (Takakuwa 2017). It needs a delay between cue and reward. Tongue shape inside the mouth needed X-ray video (Laurence-Chasen 2023).

**8. Ear position and movement.** Not on the current list. In macaque area 8B, 145 of 195 neurons fired before ear movements and 40 more before ear and eye movements (Bon 1994). Ear flattening is a coded facial action and part of lip-smacking (Parr 2010; Morozov 2021). In humans, ear-muscle activity shows the direction of auditory attention (Strauss 2020). I found no macaque study using ear video to measure attention, so it is exploratory.

**9. Joystick path: hesitation, curvature, changes of mind.** Premotor activity showed a forced switch of reach plan as early as 100 ms after the go signal, before movement began; some reaches then curved (Pastor-Bernier 2012, one monkey). Likely changes of mind can be decoded from macaque prefrontal activity before commitment (Kiani 2014). Needs a graded joystick and a task that allows revision.

**10. Force on the lever or joystick (contact, cheap).** Noradrenaline neurons fired more with pupil dilation and effort (Varazzani 2015), and lowering noradrenaline reduced force without changing willingness to work (Jahn 2018), both in macaques. The one hardware addition I would consider: a force sensor inside a handle the animal already holds.

**11. Pain and discomfort score.** The cynomolgus grimace scale uses orbital tightening, brow lowering, cheek tightening and hunched posture (43 animals; agreement between observers 0.67, within observer 0.79). Its correlation with behavior was weak, 0.22 to 0.35 (Paterson 2023). It was tested after surgery; I found no rhesus validation. Use it to prompt a person to look, never as a verdict.

**12. Scratching, yawning, repetitive movement, teeth grinding.** Scratching fell with an anti-anxiety drug and rose with an anxiety-causing one (Schino 1996, seven male macaques). Yawning is ambiguous: it varies with male hormones, rank and tension (Anderson 2010) and with dopamine D3 drugs (Martelle 2014). Self-directed and fine-motor repetitive behaviors went with perseveration (r = 0.58 and 0.68, 15 rhesus), but whole-body ones did not (Pomerantz 2012, excerpts); pacing cannot be read simply as poor welfare (review, Poirier 2017). UK guidance lists teeth grinding as abnormal (NC3Rs web page). Microphones and jaw points might detect it (inferred).

**13. Call types.** Macaque prefrontal neurons predict trained calls (Hage 2013). Individual macaques were told apart from 651 coo calls with 0.81 to 0.82 balanced accuracy (Kimpara 2026). Inferred: expect few calls from a lone animal.

**14. Unsupervised behavior units.** Keypoint-MoSeq finds sub-second units from tracked points, mostly shown in mice (Weinreb 2024). In freely moving macaques, such units were tied to firing in six prefrontal regions (Voloh 2023), and prefrontal and temporal cortex encoded 24 natural behaviors (Testard 2024). A chair allows a much smaller repertoire.

**15. Blinks, as events.** Blinks change macaque V1 activity, in opposite directions during video viewing and rest (Murali 2025), so mark every blink. Dopamine drugs acting on D1 and D2 receptors raise blinking in vervets (Elsworth 1991), but a D2 drug lowered it in marmosets by making them sleepy (Kotani 2016), and human brain scans found no positive link with dopamine synthesis (van den Bosch 2023, 94 people; Sescousse 2018, 20 people).

## Summary table

| # | Signal | Extra equipment | Feasible here | Live or later | Main risk |
|---|---|---|---|---|---|
| 1 | Eye-state set | none | high | raw 1000/s eye data live | filtering, pupil artifact |
| 2 | Fixation drift | none | medium | raw eye data live | pupil artifact |
| 3 | Whole-face state | none | high (medium across animals) | later, while video exists | labels per animal |
| 4 | Motion energy | none | high | later; cheap to compute live | eye movements mixed in |
| 5 | Drowsiness | none | high to record, medium to validate | later, from eye data | no macaque standard |
| 6 | Movement vigor | none | high | later; raw joystick trace live | saccade size, posture |
| 7 | Licking, mouth, tongue | none | high | later | spout hides the mouth |
| 8 | Ears | none | medium | later | head holder may hide ears |
| 9 | Joystick path | none | high if graded | full path live | task design |
| 10 | Grip or lever force | cheap, **contact** | medium | **live only** | noise, calibration |
| 11 | Pain score | none | medium | later | not validated in a chair |
| 12 | Scratch, yawn, repetition, grinding | none | high; grinding low to medium | later, video and raw sound | rare events, meaning |
| 13 | Call types | none | medium | later, raw sound | few calls |
| 14 | Behavior units | none | medium | later, saved points | small repertoire |
| 15 | Blink events | none | high | later, from eye data | over-reading dopamine |

No row adds infrared light. Only row 10 adds electronics.

## What to change now (inferred)

- Label from the start: three points per ear, brow, lids, nostrils, lip corners, mid-lips, jaw tip, tongue tip, and both wrists and fingertips.
- Save unfiltered two-eye gaze, pupil and lid data, plus tracking quality.
- Compute face, ear, hand and motion-energy signals **before** any full video is deleted. Check on a sample that compression does not change them.
- Save the whole joystick and lever trace.

## Not worth it, and why

- **Eye vergence as an alertness or depth measure.** Pupil change alone created up to 2° of false vergence in a video tracker (Hooge 2019, humans).
- **Eye torsion.** Measured in humans during head tilt (Yang 2023). It needs saved eye images, and I found no macaque use for alertness or attention.
- **Eardrum oscillations with eye movements.** Real in macaques (Lovich 2023), but recorded in the ear canal.
- **Blink rate as a dopamine measure, or an automatic emotion label.** The evidence supports events, movements and states, not chemicals or named feelings.
- **Scalp movement and hair raising.** A short search found nothing usable in macaques.

## Searches and gaps

I ran about 200 PubMed queries, three on Consensus (three results each) and two on the web, plus one welfare page. Topics: those above, plus tremor, sniffing, startle, hand preference, sleep scoring and video compression. Many narrow queries returned nothing.

**Not found, for macaques:** a validated video drowsiness score, automatic grimace scoring, ear video as an attention measure, a teeth-grinding study, the effect of compression on face tracking, or fidgeting norms in the chair.

## References opened

Anderson 2010 10.1159/000307082 · Bon 1994 10.1007/BF00227513 · Cowley 2020 10.1016/j.neuron.2020.07.021 · Eggert 2026 10.3758/s13428-026-03103-z · Elsworth 1991 (no DOI listed; PMID 1682479) · Gabbott 2013 10.1111/ejn.12171 · Hafed 2013 10.1111/ejn.12127 · Hage 2013 10.1038/ncomms3409 · Hooge 2019 10.1016/j.visres.2019.01.004 · Jackson 2016 10.1080/15389588.2015.1055327 · Jahn 2018 10.1007/s00213-018-4963-z · Johns 2021 10.1088/1361-6579/abd5c3 · Johnston 2022 10.1093/cercor/bhab418 · Joshi 2016 10.1016/j.neuron.2015.11.028 · Kawagoe 2004 10.1152/jn.00721.2003 · Kiani 2014 10.1016/j.cub.2014.05.049 · Kimmel 2012 10.3389/fnbeh.2012.00049 · Kimpara 2026 10.1007/s10329-026-01253-4 · Kotani 2016 10.1016/j.bbr.2015.11.028 · Laurence-Chasen 2023 10.1038/s41467-023-38586-3 · Liska 2024 10.7554/eLife.87736 · Lovich 2023 10.1098/rstb.2022.0340 · Malevich 2020 10.7554/eLife.57595 · Martelle 2014 10.1124/jpet.114.214833 · McFarland 2016 10.1523/JNEUROSCI.4660-15.2016 · Morozov 2021 10.1523/ENEURO.0117-21.2021 · Murali 2025 10.1093/cercor/bhaf247 · Musall 2019 10.1038/s41593-019-0502-4 · NC3Rs page https://macaques.nc3rs.org.uk/node/56 (read 2026-12-25 through a page summarizer) · Parr 2010 10.1002/ajpa.21401 · Pastor-Bernier 2012 10.3389/fneng.2012.00005 · Paterson 2023 10.1038/s41598-023-30380-x · Poirier 2017 10.1016/j.neubiorev.2017.09.010 · Pomerantz 2012 10.1016/j.bbr.2012.02.019 · Saez 2017 10.1016/j.neuron.2017.06.012 · Schino 1996 10.1002/(SICI)1522-7154(1996)2:4<186::AID-ANXI5>3.0.CO;2-M · Seideman 2018 10.1038/s41467-018-05319-w · Sescousse 2018 10.1111/ejn.13895 · Strauss 2020 10.7554/eLife.54536 · Takakuwa 2017 10.7554/eLife.24459 · Talluri 2023 10.1038/s41593-023-01459-5 · Testard 2024 10.1038/s41586-024-07178-6 · Tlaie 2025 10.1038/s41467-025-60296-1 · Tremblay 2023 10.1038/s41593-022-01220-4 · Umemoto 2023 10.1167/jov.23.1.17 · van den Bosch 2023 10.7554/eLife.83161 · Varazzani 2015 10.1523/JNEUROSCI.0454-15.2015 · Voloh 2023 10.1016/j.celrep.2023.113091 · Weinreb 2024 10.1038/s41592-024-02318-2 · Yang 2023 10.1002/acn3.51921 · Yu 2022 10.7554/eLife.74168
