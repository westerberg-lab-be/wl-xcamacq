<!-- A literature search of 2026-12-25 by an agent, kept as it wrote it. Mostly abstracts were read. Twelve of its main papers were opened again by a second reader the same day (abstracts). Recommendations here are not decisions: those are in docs/decisions.md. -->
# Context and confounds: what around and before a session is worth recording

Written 2026-12-25. "Inferred" marks my reasoning, not a paper's finding. Sample sizes are given only where I saw them.

## Main message

Most of the value here is not new sensors. It is about 15 facts written down on the day, plus state measures computed from trial data the rig already has. Most **cannot be recovered later from video**.

The best-supported items are weekend and daily weight change, water drunk so far in the session, engagement state, and sleep the night before. The evidence for air quality, air pressure and odor is weak or comes from other species.

## Ranked candidates

| # | Candidate | Equipment | Live or later | Feasibility |
|---|---|---|---|---|
| 1 | Fluid ledger: water so far in session, 24 h and weekend intake, weight change, fluid type | None; a check of delivered volume (cheap) | Reward log live; intake that day | High |
| 2 | Engagement state from trial data | None | Later, if every trial event is saved | High |
| 3 | Slow neural drift, with pupil and microsaccades | None | Later, from neural and eye data | High |
| 4 | Sleep the night before (home-cage video) | Cheap to moderate | Overnight, live | Medium |
| 5 | Drugs, anesthesia, health, implant and wound log | None | That day | High |
| 6 | Clock time, lights-on time, time since leaving cage, time in chair | None | That day | High |
| 7 | Sound above 20 kHz, sound level, vibration | One ultrasonic microphone (cheap to moderate) | Live | High |
| 8 | Social log: partner, separation, rank, fights | None | That day | High |
| 9 | People: who handled, who was present | None | That day | High |
| 10 | Ovarian cycle day (females only) | None | That day | High |
| 11 | Visible light in the booth | Light sensor (cheap) | Live | High |
| 12 | Carbon dioxide in the booth | Wired sensor (cheap) | Live | High |
| 13 | Training and image-exposure history | None | Later, if past sessions are logged | High |
| 14 | Saliva cortisol, urine concentration (**sample needed**) | Assay (moderate) | That day | Medium |

### 1. Fluid ledger
- **Weekend weight change predicted Monday's work.** In 4 male rhesus over 16 weeks, animals that lost weight over the weekend did more trials on Monday. The paper prints "R2 = −0.49, p < 0.01"; the minus sign suggests this is r. After free weekend water the median was 686 trials, against the authors' target of 1000. Full text, [10.1523/ENEURO.0195-16.2016](https://doi.org/10.1523/ENEURO.0195-16.2016).
- **Water drunk so far matters within a session.** In macaques, correct trials fell steadily as accumulated reward rose, rose with reward size and fell with delay. Reaction times followed the same pattern with more noise. [10.1152/jn.90959.2008](https://doi.org/10.1152/jn.90959.2008).
- **Hydration changes choices, not only effort.** Monkeys' risk attitude depended on blood osmolality ([10.1073/pnas.1308718110](https://doi.org/10.1073/pnas.1308718110)) and, in 3 monkeys, on satiation within the session ([10.3389/fnins.2019.00816](https://doi.org/10.3389/fnins.2019.00816)). The first study found more risk aversion when thirstier.
- **Fluid type matters, differently for each animal** (rhesus, [10.1177/0023677218801390](https://doi.org/10.1177/0023677218801390)).
- **How here:** log commanded volume per drop, fluid type and batch, and a running total. Weigh the reservoir before and after, or add a wired scale or flow sensor, so that *delivered* volume is known. Record supplements, food time and amount, and weight at a fixed time. Inferred: commanded and delivered volume can differ with line pressure, clogs or spills; I found no monkey paper measuring this.
- **Risk:** satiety, fatigue and clock time rise together. Varying start time or reward size helps separate them.

### 2. Engagement from trial data
- Compute per trial: time to start, reaction time, fixation breaks and aborts, omissions, early responses, hits, false alarms, pauses, and trials per minute.
- **Evidence:** ventromedial prefrontal neurons in monkeys tracked willingness to work, which varied with trial number and recent trials ([10.1093/cercor/bhw351](https://doi.org/10.1093/cercor/bhw351)). In a monkey ECoG study, frontal beta power changed within a session and reset after spontaneous pauses, while signs of fatigue kept growing ([10.1093/cercor/bhv006](https://doi.org/10.1093/cercor/bhv006)). So mark pauses.
- A hidden Markov model found "engaged" and biased states lasting tens to hundreds of trials in mouse data; human data were also analyzed ([10.1038/s41593-021-01007-z](https://doi.org/10.1038/s41593-021-01007-z)).
- **Risk:** the measures disagree. Report several.

### 3. Slow neural drift
- In 2 macaques, V4 and prefrontal activity drifted over tens of minutes together with hit and false-alarm rates. The authors read it as impulsivity, not a change in sensory coding ([10.1016/j.neuron.2020.07.021](https://doi.org/10.1016/j.neuron.2020.07.021), full text searched for key passages).
- That drift tracked pupil size and microsaccade rate ([10.1093/cercor/bhab418](https://doi.org/10.1093/cercor/bhab418)).
- In 21 mice, thirst set a brain-wide activity mode that changed with satiety ([10.1126/science.aav3932](https://doi.org/10.1126/science.aav3932)).
- **Risk:** probe movement and temperature may also look like drift. Brain temperature varies by 2–4 °C in normal behavior (review, [10.1080/23328940.2019.1691896](https://doi.org/10.1080/23328940.2019.1691896)), and cortical cooling widened spikes and lowered firing in awake marmosets ([10.3389/fncir.2021.786740](https://doi.org/10.3389/fncir.2021.786740)). Save probe-motion estimates, and any temperature the implant already gives.

### 4. Sleep the night before
- **Strong for severe loss:** one night without sleep badly impaired a memory task in monkeys ([10.1371/journal.pbio.0030299](https://doi.org/10.1371/journal.pbio.0030299)); 24–48 h impaired all 6 male rhesus tested ([10.1016/j.bbih.2023.100683](https://doi.org/10.1016/j.bbih.2023.100683)).
- **Suggestive for ordinary variation:** in 5 rhesus, lower sleep efficiency went with worse next-day set-shifting. The disruption came from methamphetamine, so drug and sleep effects are mixed ([10.1016/j.jpet.2025.103693](https://doi.org/10.1016/j.jpet.2025.103693)).
- **Nothing need be worn:** a night infrared camera with movement detection separated 6 self-injuring rhesus from the other 7 ([10.1016/j.applanim.2017.09.002](https://doi.org/10.1016/j.applanim.2017.09.002)). Collar actigraphy matched video scoring of relaxed sleep in 97.57% of epochs in 10 cynomolgus ([10.24272/j.issn.2095-8137.2020.056](https://doi.org/10.24272/j.issn.2095-8137.2020.056)), but it is worn.
- **Risk:** needs a camera in the housing room and **adds infrared light there** (light-safety approval). Pair-housed animals must be told apart. Movement is not sleep staging.

### 5. Drugs, anesthesia, health, implant
- After one 10 mg/kg ketamine dose, food intake fell by 48% (male rhesus, a trend) and 40% (females) at 24 h, and stayed low for days. Some vervets that only *watched* also ate less ([10.1002/ajp.20421](https://doi.org/10.1002/ajp.20421)). So log room-mates' procedures too.
- Chronic implants raise infection and inflammation risk ([10.1038/laban.997](https://doi.org/10.1038/laban.997)).
- **How:** drug, dose, time; days since anesthesia; wound score with a photo; stool and appetite scores.

### 6. Time
- Memory was best at midday in Japanese macaques ([10.1186/s13041-023-01022-0](https://doi.org/10.1186/s13041-023-01022-0)). A human review found differences by task, in conflicting directions ([10.1007/s11325-023-02895-0](https://doi.org/10.1007/s11325-023-02895-0)).
- Chair agitation and cortisol fell over 7 days in male rhesus. Six months later calm behavior remained but most hormonal adaptation was gone ([10.1016/j.physbeh.2004.02.031](https://doi.org/10.1016/j.physbeh.2004.02.031)). **So days since last chaired is worth logging, and a calm animal is not proof of low stress.**

### 7. Sound and vibration
- **The two microphones miss part of what the animal hears.** Three Japanese macaques heard 28 Hz to 37 kHz at 60 dB ([10.1121/1.428121](https://doi.org/10.1121/1.428121)). The microphones stop at 20 kHz.
- Many laboratory sound sources reach above 20 kHz (40 sources, 10 sites, [10.1017/S0962728600021448](https://doi.org/10.1017/S0962728600021448)).
- Loud noise (105 dB) impaired spatial working memory in monkeys, but not visual discrimination ([10.1001/archpsyc.55.4.362](https://doi.org/10.1001/archpsyc.55.4.362)).
- **How:** one microphone sampled at 96 kHz or more, calibrated in dB. The chair accelerometer may already cover vibration; add one on the booth floor to separate building from animal. Survey first; stop if nothing appears above 20 kHz.

### 8–11. Social, people, cycle, light
- **Social:** in 20 paired female rhesus, urinary cortisol related to overnight separation in tense pairs, and to dominance ([10.1002/ajp.22762](https://doi.org/10.1002/ajp.22762)). For rank and cognition the evidence is mostly null: 25 females, no main effect ([10.1101/2025.08.01.667938](https://doi.org/10.1101/2025.08.01.667938), preprint).
- **People:** an observer changed behavior in 20 rhesus not used to one ([10.1016/j.applanim.2009.11.002](https://doi.org/10.1016/j.applanim.2009.11.002)). Male experimenters' scent stressed mice and rats ([10.1038/nmeth.2935](https://doi.org/10.1038/nmeth.2935)). Log a staff code, not a name.
- **Cycle:** effects depend on the task and conflict. Spatial memory was worse near ovulation in 4 rhesus ([10.1016/s0306-4530(01)00017-8](https://doi.org/10.1016/s0306-4530(01)00017-8)). In cynomolgus, reversal errors were *fewer* at high estradiol and working memory did not change consistently ([10.1016/j.yhbeh.2015.04.017](https://doi.org/10.1016/j.yhbeh.2015.04.017)).
- **Light:** inferred: visible light drives the pupil, which is used above as a state measure, so log level (and spectrum once). Record the housing light cycle too.

### 12. Carbon dioxide: a ventilation check, not a performance measure
- **Mixed, leaning null, in humans.** One study of 24 found lower scores ([10.1289/ehp.1510037](https://doi.org/10.1289/ehp.1510037)). A trial of 398 found no systematic effect up to 4200 ppm, nor of cabin-level air pressure ([10.1016/j.ijheh.2026.114809](https://doi.org/10.1016/j.ijheh.2026.114809)). Pure CO2 at 3000 ppm did nothing, but the same level from people's own breath and body gases did ([10.1111/ina.12284](https://doi.org/10.1111/ina.12284)).
- In 8 chaired rhesus, 5–10% CO2 raised breathing rate and cortisol ([10.1016/0024-3205(89)90275-0](https://doi.org/10.1016/0024-3205(89)90275-0)). No normal room reaches that.
- Still worth it: it would show a failed booth fan, and it could confound the breathing signal (inferred). Use a wired sensor, and test it for electrical noise beside the probes.

### 13–14. History and samples
- Recent exposure to an image changed V4 responses and improved detection in 2 macaques ([10.1523/JNEUROSCI.1764-23.2024](https://doi.org/10.1523/JNEUROSCI.1764-23.2024)). Log every image shown, by day.
- Saliva was collected from 21 of 23 unrestrained rhesus ([10.1002/1098-2345(200010)52:2<93::AID-AJP3>3.0.CO;2-B](https://doi.org/10.1002/1098-2345(200010)52:2%3C93::AID-AJP3%3E3.0.CO;2-B)). Best as an occasional check.

## What reporting standards ask for
- **ARRIVE 2.0** asks for timing and frequency of procedures, housing and enrichment, a justification for withholding water or single housing, the light cycle and lights-on time, and welfare monitoring ([10.1371/journal.pbio.3000410](https://doi.org/10.1371/journal.pbio.3000410), [10.1371/journal.pbio.3000411](https://doi.org/10.1371/journal.pbio.3000411); the second read in extracts).
- **NC3Rs fluid-control guidance** asks for daily weight, an individual baseline intake that is re-measured, and daily health checks ([10.1016/j.jneumeth.2010.09.003](https://doi.org/10.1016/j.jneumeth.2010.09.003); abstract and the NC3Rs web page).
- **NWB** ([10.7554/eLife.78362](https://doi.org/10.7554/eLife.78362)) has fields for weight, age, sex, drugs, surgery and experimenter. In the schema parts I read I saw none for fluid, sleep, housing or cage mates. These would need a lab extension.

## Not worth it, or not yet
- **Air pressure:** null in the 398-person trial. A free weather record is enough.
- **Odor or volatile-compound sensors:** human evidence is mixed and I found nothing in macaques. Log cleaning products and perfume instead.
- **Collar actigraphy:** valid, but worn. Try video first.
- **Blood osmolality:** needs blood.
- **Electrical-noise sensor:** inferred: the neural recording already shows it. Log which devices were on.

## Searches and gaps
PubMed (about 115 queries), Consensus (2), web search (3) and publisher or standards pages. Unless marked otherwise, I read abstracts only. bioRxiv was not searched directly. **Searched for and not found:** a macaque study linking *natural* night-to-night sleep to next-day neural data; macaque tests of experimenter sex, room CO2 or odor; daily transport from cage to rig (only a 24 h journey, [10.1080/10253890801903359](https://doi.org/10.1080/10253890801903359)); time of day in chaired visual tasks; a metadata standard specific to primate electrophysiology. My terms were narrow: "not found" does not mean absent.
