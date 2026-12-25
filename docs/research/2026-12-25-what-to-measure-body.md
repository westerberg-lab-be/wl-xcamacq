<!-- A literature search of 2026-12-25 by an agent, kept as it wrote it. Mostly abstracts were read. Twelve of its main papers were opened again by a second reader the same day (abstracts). Recommendations here are not decisions: those are in docs/decisions.md. -->
# The body's physiology: what else can be measured without attaching anything

Searched 2026-12-25. "I infer" marks my reasoning; the rest is what papers report. I read PubMed abstracts, or relevant passages of the whole text where marked **[full]**.

## Three findings that change the current plan

1. **Heart rate from infrared video is less certain in macaques than in people.** Two macaque studies disagree.
   - Unakafov 2018 **[full]**: color video of 4 awake, head-stabilized rhesus was within 5% of the oximeter in 83% of epochs. Their three near-infrared sessions **failed** (mean error 37 to 97 beats/min). The abstract omits this.
   - Froesel 2020 **[full]**: infrared video worked, with the best region between the eyes at the base of the snout. But the comparison with ECG was in *anesthetized* monkeys (2 animals, infrared coherence 0.66 and 0.52). Awake infrared video showed plausible responses to screams and faces, but I found no awake ECG check.
   - So it is unproven here until checked against contact sensors.
2. **Save the skin signal before compression.** Three human studies found that compression degrades the pulse signal (Rapczynski 2019; Nowara 2021; Cerina 2019). Cerina found beat-to-beat variability worsens in step with H.264 compression. Our 50 Mb/s is about 37:1 for 1920 × 1200, 8-bit, 100/s (arithmetic). None tested our settings.
3. **I found no study of radar beside electrophysiology**, for or against. It needs a bench test.

## Ranked candidates

**1. Nose and face temperature, by thermal camera (new; costly; no added light).**
An arousal signal separate from the pupil. In 4 rhesus facing a threatening person, the nose cooled within 10-30 s (Nakayama 2005). Threat videos did the same, together with skin conductance responses; screams or coos alone did not (Kuraoka 2011). Berthier 2025 found that it follows arousal intensity in 14 wild crested macaques. It is too slow for short trials, and juice on the muzzle will confound it (I infer). It does not separate good from bad states: the nose tip also cooled during toys and tickling (Chotard 2018, monkeys and apes), yet warmed during pleasant touch (Grandi 2016, one rhesus).

**2. Breathing waveform at the nostrils, from the same thermal camera.**
Gives each breath's timing. In 20 people it agreed closely with a nostril thermistor (Fei 2010); in 5 calves it matched flank counts (R² = 0.93, Lowe 2019). I found no macaque test.

**3. Seat or chair force: heartbeat, breathing, restlessness and live weight (contact through the chair; cheap).**
A strain-gauge chair gave heart rate variability closely matching ECG in 20 seated people (r > 0.97, Singh 2025). Accelerometers also pick up the heartbeat in people (Alametsä 2009), so **try the existing chair accelerometer first**. I found no monkey study; a lighter, restless animal in a stiff, heavy chair will be harder (I infer). Even if heartbeat fails, load cells should give restlessness and weight.

**4. Heartbeat and breathing phase as a covariate for the neurons (analysis; no equipment).**
The best reason to save *beat times*, not only rate.
- Macaque: some orbitofrontal and cingulate neurons encode trial-by-trial heart rate, independent of reward value (Fujimoto 2021). Heart rate and pupil each relate to reaction time, with different strength (Issar 2026). Prefrontal area 12 neurons are coupled to heart rate (Xu 2026, preprint).
- Human: about 70% of thalamic and subthalamic neurons followed heartbeat, beat interval or breathing (De Falco 2024). Firing covaried with cardiac cycle length in 25 of 150 units (Kim 2019).
- Caution: pulsation also moves the probe (Watters 2025), which can make a neuron look heart-locked.
- The neural recording may itself carry a pulse (I infer; no validation found). DREDge tracks fast motion from field potentials (Windolf 2025), so existing recordings can be checked for free.

**5. Saliva: cortisol and alpha-amylase (sample; assay costs).**
The best welfare evidence here. In rhesus doing neurophysiology, fluid control raised salivary cortisol by 55% and implant cleaning by 27% (under free fluid), while training sessions did not; the authors call these mild (Pfefferle 2018). They chewed flavored swabs. Amylase is faster: peak about 4 min after a stressor, baseline by about 10 min, but from only four usable tests (Broche 2019, Japanese macaques). Sample at a fixed clock time, as cortisol has a daily rhythm. Juice may dilute samples (I infer).

**6. Urine concentration: specific gravity or osmolality (sample; cheap).**
Gray 2016 **[full]**: urine osmolality, creatinine and specific gravity all differed between fluid protocols and free water, while blood sodium, urea, creatinine and hematocrit did not. Blood osmolality tracks motivation closely: it falls within 30 min of drinking (Yamada 2010, 3 rhesus) and relates to error rate (Minamimoto 2012, 2 monkeys). But it needs blood, so it is outside our default. *Any use to set fluid limits is a welfare decision for the lab head.*

**7. Sleepiness, from the eye tracker (no equipment).**
Slow lid closure rose after sleep loss and tracked vigilance variability in 12 drivers (r = 0.68, Jackson 2016). In macaque medial prefrontal cortex, 28% of 249 cells roughly tripled their firing with eye closure (Gabbott 2013), so unlabeled drowsiness is a confound. Eye compensation for heartbeat-driven head motion also varies with drowsiness (Yamanaka 2024 **[full]**, 15 people), but head fixation would probably remove it (I infer).

**8. Radar (already under study; adds radio and electrical noise).**
Zhang 2024 **[full]**: a 58-63.5 GHz radar on 8 awake chaired macaques gave errors of 0.88 beats/min and 1.75 breaths/min. Conditions were favorable: about 60 s sitting still, limbs gently strapped, 30 s averages, 0.6 m away. The authors say larger movements defeat it. Minami 2024 measured breathing in outdoor rhesus from over 5 m. Unlike video, it works through fur.

**9. Swallowing (no equipment, if the throat is in view).**
Separates "licked" from "drank". Neck-skin motion in ordinary video tracked swallows in people with swallowing disorders (r = 0.67, Chesney 2023). Tongue motor cortex fires with swallows (Martin 1997, 2 monkeys, using muscle electrodes). Fur and the neck plate may hide it. Label a throat keypoint now.

**10. Reproductive cycle, if any animal is female (daily note; optional color photo).**
In 14 female cynomolgus, reversal errors varied across the cycle; working memory did not consistently (Kromrey 2015). Face color changes around the fertile phase (Higham 2010), but mono 940 nm cameras cannot measure redness. A menses note costs nothing.

## Table

Evidence species: M macaque, P other primate, H human, A other animal.

| # | Candidate | Equipment | Contact, light or noise | Species | Feasible | Main risk | Live or later | DOI |
|---|---|---|---|---|---|---|---|---|
| – | Heart rate, infrared video (decided) | none | none | M (mixed), H | medium | fails awake in infrared | **LIVE**: skin-region averages, unrounded | 10.1371/journal.pone.0202581; 10.1038/s41598-020-74954-5 |
| – | Heart rate variability, video | none | none | H | low | weaker in infrared (r = 0.50 vs 0.70 color) | **LIVE** | 10.1109/JBHI.2020.3018394 |
| 1 | Nose temperature | costly | none | M, P | high | confounds; slow | **LIVE** (new device) | 10.1016/j.physbeh.2005.03.009; 10.1016/j.physbeh.2010.11.029; 10.1016/j.physbeh.2025.114904; 10.1002/ajp.22863; 10.1016/j.dib.2016.09.029 |
| 2 | Nostril breathing | same camera | none | H, A | medium | nostrils out of view | **LIVE** | 10.1109/TBME.2009.2032415; 10.3390/ani9080535 |
| 3 | Seat force | cheap | chair contact; wiring near rig | H | medium (restlessness high) | movement swamps heartbeat | **LIVE**; accelerometer later, if raw is kept | 10.1109/EMBC58623.2025.11254029; 10.1016/j.medengphy.2009.07.020 |
| 4 | Heart and breath phase vs neurons | none | none | M, H | medium | motion mistaken for coding | later, if beat times exist | 10.1073/pnas.2014781118; 10.1152/jn.90111.2026; 10.64898/2026.09.18.752614; 10.1073/pnas.2316365121; 10.1523/JNEUROSCI.2291-18.2019; 10.1523/ENEURO.0529-24.2025; 10.1038/s41592-025-02614-5 |
| 5 | Salivary cortisol, amylase | cheap + assays | sample | M | high | time of day; juice | sample that day | 10.1371/journal.pone.0190190; 10.1007/s10329-019-00757-6 |
| 6 | Urine concentration | cheap | sample | M | medium | timing not controlled | sample that day | 10.1523/ENEURO.0195-16.2016; 10.1016/j.jneumeth.2010.06.011; 10.1007/s00221-012-3054-3 |
| 7 | Sleepiness | none | none | H, M | high (lids) | no macaque lid threshold | later, from eye data | 10.1080/15389588.2015.1055327; 10.1111/ejn.12171; 10.1038/s41598-024-74202-0 |
| 8 | Radar | cheap | **radio and electrical noise** | M | medium | movement; interference unknown | **LIVE** | 10.1038/s41598-024-63994-w; 10.1002/ajp.23661 |
| 9 | Swallowing | none | none | H, M | low-medium | throat hidden | later, within two weeks | 10.3390/s23125392; 10.1152/jn.1997.78.3.1516 |
| 10 | Cycle | none / cheap | none | M | high (note) | females only | note that day | 10.1016/j.yhbeh.2015.04.017; 10.1093/beheco/arq047 |

Compression: 10.1109/TBME.2019.2904326; 10.1364/BOE.408471; 10.1515/bmt-2016-0234.

## Light: 940 nm and pulsing

- 940 nm can work: in 19 newborns, 850 and 940 nm video came within 3 beats/min, in motion-free stretches only (Paul 2020, 10.1088/1361-6579/ab755c). In 20 older adults, infrared was worse than color (error 1.03 vs 0.48 beats/min; Yu 2021).
- Accurate pulse during motion was shown with several infrared wavelengths (van Gastel 2015, 10.1109/TBME.2015.2390261). We have one; another would be **added light**.
- Pulsing is workable when camera and light are synchronized: one study did so at 639 and 850 nm on 10 human fingers, though reflected-light pulse quality was poor (Herranz Olazábal 2022, 10.3390/s22166059). Lamp flicker could mimic a pulse (I infer), so keep a static gray patch in view as a reference.

## Not worth it, and why

- **Blood oxygen by camera.** Needs two calibrated wavelengths (Verkruysse 2017, 10.1213/ANE.0000000000001381, humans), so added light.
- **Laser speckle for pulse or skin blood flow.** Within about ±2 beats/min through blankets in patients (Que 2024, 10.3390/s24196374), but it adds **laser** light.
- **Core temperature from a thermal camera.** In wild vervets, surface temperature followed climate, not core temperature (McFarland 2020, 10.1002/ajp.23204). Non-contact infrared did not match rectal readings in 50 rhesus (Brunell 2012), though it agreed with telemetry in sedated cynomolgus (Laffins 2017). PubMed lists no DOI for these two: PMC3400698, PMC5250500.
- **Blood pressure by video.** The better human result needed green plus infrared light (Huang 2023, 10.1109/EMBC40787.2023.10340068).
- **Sweating or skin conductance.** Useful in macaques (Laine 2009, 10.1152/jn.91110.2008), but needs electrodes. Color video reached only r = 0.57-0.63 in people (Braun 2023, 10.1364/BOE.507949).
- **Heart rate from pupil rhythm.** One human study claims it, with no error figure in the abstract (Park 2018, 10.1016/j.ijpsycho.2017.07.014).
- **Gut sounds.** No contactless or monkey work found.
- **Urinary oxytocin.** Measurable in rhesus urine (Zhang 2026, 10.1002/bmc.70349), but it does not resolve a session's events. Urinary C-peptide does track food intake (Girard-Buttoz 2011, 10.1371/journal.pone.0018042).
- **Tremor, muscle tone.** No contactless macaque method found.

## What to do first

1. Save, live and unrounded, the mean brightness of several bare-skin patches (between the eyes, muzzle, lids) and one gray patch, for every frame.
2. Keep raw chair-accelerometer data at full rate and look for heartbeat and breathing.
3. Validate video, accelerometer and radar together against a contact oximeter or ECG (**contact; needs approval**).
4. Test the radar on and off beside probes in saline.
5. Borrow a thermal camera before buying.

## What I searched, and did not find

About 95 PubMed queries, two Consensus and three web searches; not bioRxiv directly.
Not found (which does not prove absence): ballistocardiography in monkeys; radar interference with neural recording; contactless blood oxygen in macaques; heart rate variability from video in macaques; thermal breathing in macaques; saliva osmolality in macaques; lid closure validated for sleepiness in macaques; compression effects on a macaque pulse signal.
