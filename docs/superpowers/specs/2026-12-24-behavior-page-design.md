# The behavior page: design

**Status:** approved by the PI, 2026-12-24.
**Changes** the design of 2026-12-16 in §4.5 (state warnings) and §6 (what the console shows: "always" and "session"),
and the plan's Tasks 12 and 13. The setup page is not in it.

**Added 2026-12-26 (PI),** from `docs/mockups/sketches/2026-12-26-*.png`: a fifth picture, face front; while the head is free, a drawn
head in the eyes' place and a row each for its turn, nod and tilt; a click on a row's name zooms its axis; a checkbox hides a row, on
this page only. The head's panel says whether it is still, by the signal the message's table names, and for how long as far back as the
page's steps reach. Then the cameras no longer fit whole in a 1280 x 860 window (§2.2), as in the sketch, unless rows are hidden.

Marks: **(PI)** decided in dialogs on 2026-12-24, on sketches with a drawn animal and made-up numbers. **[call]** mine,
to correct while reading. ASSUMED: a starting number, a setting, not a measurement.

## 1. What it is for

One person at the rig (PI) watches the animal and the task during a session. The page serves four uses (PI): tasks
that react to behavior, movement data for science, watching the animal's state, and a record to look back at. In one
look it answers:
1. How is the animal: calm, drowsy, restless, not drinking, looking away?
2. What did it just do, and did that follow the reward?
3. Can I trust what the page says?

**Not in it:** replay after the session, labeling and training, the setup page, any control of a lamp, a reward or a
task. **It would be a failure if** it showed "off" or "calm" for something that was not measured, if a past picture
could be taken for a live one, or if drawing it ever delayed a live signal or the recording.

## 2. The page, top to bottom

It is a tab of wl-xcon's console, in the look of the eye tracker's approved pages (wl-xgaze's
`docs/mockups/console.css`): the top bar above, the side column on the right.

    +--------------------------------------------------------------+-----------+
    | [RESTLESS] [LOOKING AWAY]  2.4 x its usual ...      key       |  Eyes     |
    | Whole session  ======####=======////===                      |           |
    +--------------------------------------------------------------+           |
    | THE LAST MINUTE      reward   reward     reward              +-----------+
    | State          ================######/////                   |  Behavior |
    | Tongue out     ~~~~~~~~~~~~~~~~~~~~~~~~~~   confidence        |  states   |
    |                  = = =     = = =            on               |  faces    |
    | ... one row a signal ...                                     |  lost, age|
    +--------------------------------------------------------------+           |
    | CAMERAS, LIVE   [face l] [face r] [body l] [body r]          |           |
    +--------------------------------------------------------------+-----------+
    | RECORDING  hours of video left, files waiting, not measured  |
    +--------------------------------------------------------------+

### 2.1 State (PI: by color, without a bar, a sound or a button to press)
- **Each state that holds** is named in its color, with its reason and since when.
- **A strip for the whole session,** and the same strip as the first row of the last minute.
- **Two states at once are striped like a barber pole** in both colors (PI). Three give three stripes **[call]**.

| State | Color | |
|---|---|---|
| Calm | `#133427` | the console's own dark green; no state holds |
| Drowsy | `#452D81`, outlined `#FAF8F3` | the outline is the PI's |
| Restless | `#E6A646` | the console's amber |
| Not drinking | `#67B2EA` | |
| Looking away | `#6F809A` | |
| Not measured | dashed `#E6A646` on `#382A12` | (PI) the mark of a signal that is not measured |

- **Color is never the only sign:** the names stand beside the strip, and pointing at a stretch gives its name,
  reason and times **[call]**.
- **A short state never vanishes from the session strip:** anything that held is at least 2 px wide **[call]**.
- **When the strip says "not measured" [call]:** when no state holds, and drowsy or restless cannot be judged for a
  lost input (camera, lamp, model, likelihood, sound input) or because the animal's usual is not known yet (a new
  animal's first minutes: "learning its usual"). A state that is not set up yet (looking away, until the stereo
  calibration) or has nothing to judge (not drinking, before the first reward) is said in words and does not turn the
  strip amber; otherwise it would be amber for months. For a gap shorter than §2.2's setting the strip keeps its last
  color; past it, the strip is amber from the gap's start.

### 2.2 The last minute
- **One row a signal,** in the order of the rig's signal file, each about 19 px high (PI: more compact than
  the first sketch), so 12 signals and the cameras fit a 1280 x 860 window. With more than 16 signals the rows scroll
  inside their box **[call]**. A display file of the rig
  gives each signal its readable name and its group, for the page only; the signal file's contract does not change, and
  a signal the display file leaves out shows its own name, ungrouped **[call]**.
- **In each row (PI):** a bar while the signal is on, and above it a thin line with its threshold dashed.
  - A signal read from **keypoints** shows its **confidence**: the lowest likelihood among the keypoints it reads, on a
    scale of 0 to 1, with its `floor` as the threshold. For `present`, which needs only a share of its keypoints, it is
    the likelihood of the last one needed (the k-th highest, k = the share's count), so the line is under the threshold
    exactly when the signal's condition is false.
  - A signal read from **sound** has no confidence. It shows its feature's level in dB, with `above` as the threshold.
  - An `any` or `all` shows the line and threshold of the one signal it reads whose confidence is least above its floor;
    if all are sounds, the first one's level **[call]**.
- **Reward times** are upright dotted lines through all rows: the times wl-xcon commanded each reward, in lab time.
  Rows are placed by lab time too. While either side's lab time is unknown, the page says so and draws no reward lines.
- **Not measured (PI: only when it matters):** a gap longer than a setting (ASSUMED 2 s) is drawn dashed amber from its
  start, and its reason is in words. A shorter gap, and a longer one until it reaches the setting, is a break in the
  row's own ground (`#6F809A` dots), so it is calm but never looks like "off" **[call]**. The files keep every gap.
- **The time step is 50 ms [call].** A signal that was on at any moment of a step is drawn on, so a short lick is not
  lost; the confidence drawn is the step's lowest.

### 2.3 The cameras
- **Four live pictures** with the points on them, up to 25 a second, 320 px wide as sent. A click enlarges one (PI).
- **A point under its floor is hollow (PI).** The floor is the highest one of the signals that read it; a point no
  signal reads uses a display setting **[call]**.

### 2.4 Looking back (PI: the last minutes)
- **A click on the last minute** puts a white line there, and the four pictures and their points become that moment's.
  The box gets a light border and says "Cameras, 18 s ago", "Not live", with Earlier, Later and **Back to live**.
- **Only the pictures go back.** The states, the rows and the side column stay live **[call]**.
- **It goes live by itself** after a setting (ASSUMED 60 s) without a click **[call]**.
- **Reach:** a setting (ASSUMED 5 minutes). Earlier and Later step past the minute shown, up to that.
- **Not kept: said so.** A moment without pictures says "no pictures kept", never the nearest one unmarked.

### 2.5 The side column, on every tab
The states in their colors, the two faces small, pictures lost in the last 10 s, the age of the newest points, what is
being recorded, and, when it applies, "not this animal's own model".

### 2.6 Recording [call: the design of 2026-12-16 asks for it, the sketches did not show it]
Below the cameras: hours of video the drives still hold, files waiting for the lab's storage, and for each signal the
share of the session it was not measured.

## 3. Who works out what (PI: split)

| | Judged by | From |
|---|---|---|
| Restless | wl-xspectator | body movement and shaking, against the animal's usual |
| Drowsy, from the faces | wl-xspectator | the lids seen by the face cameras |
| Looking away | wl-xspectator | the head's direction; "not set up" until the stereo calibration |
| Not drinking | wl-xcon | its rewards and our `licking` |
| Drowsy, with the eye tracker | wl-xcon | our drowsy and the eye tracker's lids |
| The one combined state shown | wl-xcon | all of these |

- **No state ever acts** on a task, a reward or a lamp. Each start and end is written down by the program that judged it.
- **Usual means both (PI):** the animal's last sessions (ASSUMED 5, median and spread) and the start of today (the
  first 10 minutes really measured, whenever they come (PI); the page says from when, if that was late). The page says which was passed. With too few
  sessions, today's start is used alone and the page says "not enough history"; before either exists, restless is not
  measured.
- **Restless (PI)** holds when the animal is outside its own normal range for 1 minute (ASSUMED), and ends when it has
  been inside for as long. Outside means above the median plus k spreads (the median absolute deviation, k ASSUMED 3
  **[call]**) of either comparison. Movement and shaking are judged apart, and either is enough; the page says which,
  with a plain factor ("2.4 x its usual"). With one of the two out, the other judges and the page says so; with both
  out, restless is not measured.
- **Drowsy (PI: the face cameras, helped by the eye tracker):** it holds when either source says so for its hold time
  **[call]**, and the page says which. With the eye tracker off or without a lid, the faces judge alone. With the faces
  hidden, the eye tracker does.
- **If wl-xspectator stops,** its states and signals are "not measured", never calm. If the eye tracker stops, only its
  share of drowsy goes.

## 4. What wl-xspectator sends for it

Nothing here touches the path from image to signal: other threads read what that path has already published.
- **The signals message is unchanged.** It has each signal's state and reason and each point's likelihood, not a
  signal's confidence or threshold.
- **New: a page message** beside the small pictures, 20 a second: for each 50 ms step and signal, whether it was on, not
  measured (with why) or off, its lowest confidence or its level, and its threshold; and the three states judged here,
  with reason, factor and since when. Its format is a contract with golden files, written with the plan.
- **It has two readers [call].** The page draws the rows from it. wl-xcon's session program reads the states and
  `licking` from it, combines them with its own and records the result, so the combined state goes on with no page open.
- **A page opened late or reloaded is filled in:** the camera computer keeps the last minute of steps and gives them on
  opening; the whole session's strip comes from wl-xcon's record. Time in which a program was down is "not measured".
- **A small program of its own on the camera computer serves the page [call]:** a browser cannot read the camera
  program's own link. It reads what the camera program publishes, gives the rows and pictures to the browser, accepts
  nothing but `past`, and can stop or be slow without the camera program noticing. Which network and address reach it
  from the console, and who may open it, is agreed with wl-xcon in the plan. Its library follows the dependency rule.
- **The last minutes of small pictures** stay in the camera computer's memory, reserved at the start, at 10 a second
  (ASSUMED), compressed as they were sent, with their points. One new command, `past`, gives the pictures nearest a
  moment and their true time. **[call]** They stay there, not on wl-xcon's computer, which runs the trials.
- **The page takes the pictures, live and past, and the page message straight from the camera computer** (wl-xcon's
  condition): no video passes through the computer that runs the trials, and drawing never loads the trial loop.
- **When the console falls behind,** pictures get fewer first; the rows never wait for them.

## 5. What this asks of others
- **wl-xcon:** the page and its drawing, the reward lines, "not drinking", drowsy with the eye tracker, the combined
  state and its record. It agreed on 2026-12-24 that this can be drawn and is new work: a scrolling strip, a list of
  reward times for the page, and reading the eye tracker's lids. For "not drinking" it needs `licking` with its
  confidence and its "not measured", which §4 gives. It goes into `docs/asks/wl-xcon.md` once this is approved.
- **wl-xgaze:** nothing new asked yet; wl-xcon reads the lids it already sends.
- **The microphones: nothing new.** Sync and Xcon confirmed on 2026-12-24 (from their documents, nothing measured) the
  route of the design's §3.4: both booth microphones go by fiber to the sync box, whose buffered copies feed the camera
  computer's card, about 20 kHz wide each. wl-xspectator alone judges sound live; the recording card keeps the record on
  the lab clock; wl-xcon reads our signals. The card samples at 50 kS/s a channel or more, reads differentially at ±5 V,
  and its own offset between left and right is measured once with one signal on both inputs.

## 6. Approaches considered
- **The page:** pictures first (shows only the present), one big picture (calmest, shows least), or **the timeline
  first (PI)**: the last minute against the rewards, at the price of smaller pictures.
- **Confidence:** a plot for each camera (calmer, but pushes the pictures off the screen), or **a line in each row
  (PI)**, which says which signal to doubt.
- **Who judges:** all in wl-xcon (one place for the rules, but nothing is judged while it is down and it must learn each
  animal's usual), all here (needs rewards and eye data sent live, which the design of 2026-12-16 rules out), or
  **split (PI)**, with rules in two places.

## 7. How we know it works
All on simulated sessions, since no camera exists:
- each state, each pair of states and each reason for "not measured" is drawn as §2 says, checked in a browser, with no
  cut or overlapping text at 1280 and 1920 px wide;
- a 20 ms signal is visible; a 1 s gap is not amber and a 3 s gap is;
- with a camera lost, with wl-xspectator stopped and with no history, the page never says "calm" or "off";
- a past picture is never without "Not live", and carries its true time;
- with a console that stops reading, no set is late and no frame is missing from the recording.

## 8. Left to the builder
The page message's bytes, the compression of the pictures, how the page draws and scrolls, the exact spacing. The final
mock-ups (the plan's Task 12) go to the PI before wl-xcon builds the page.
