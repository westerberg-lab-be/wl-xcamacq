# The behavior page, this repository's part: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
> The PI's process rule governs (2026-11-07): **a fresh builder per task, no per-task review, one whole-build review at
> the end.** A builder sees its own task, everything above Task 1, the spec, and earlier tasks' Interfaces.

**Status: approved by the PI 2026-12-24, Tasks 1 to 5 to build now.**

**Goal:** everything the behavior page shows, worked out and served from the camera computer, ending in a page the PI can
click through on a simulated session.

**Architecture:** in the camera program, off the path from image to signal, `Lines` gives each signal's confidence or
level, `Steps` gathers 50 ms of sets into one step, and `States` judges drowsy and restless; one JSON message a step
carries them. A second program, `wl_xspectator.page`, reads those messages and the small pictures, keeps the last
minutes in its own memory, and serves them to a browser, read-only. Until the camera program exists it is fed from a
folder that a simulated session wrote.

**Tech Stack:** C++20, nlohmann/json, toml++, GoogleTest; Python ≥3.11 and its standard `http.server`, numpy, pytest.
Added: Pillow (Task 4), Playwright (Task 5, development only).

**Spec:** `docs/superpowers/specs/2026-12-24-behavior-page-design.md`, approved 2026-12-24 (§N below).

## Changes to the build plan of 2026-12-19
- **Task 12** keeps its commands and `Preview`; its mock-ups of "always" and "session" are Task 5 here. "Setup" stays.
- **Task 13** loses `drowsy`, `agitated` and `looking_away` to Task 3 here. It keeps `pose_slow` and `not_own_model`.

## Order

| Task | Needs | May run beside | Waits on something outside |
|---|---|---|---|
| 1 The page message | nothing | | |
| 2 Lines and steps | 1 | 3, 4 | |
| 3 States and the animal's usual | 1 | 2, 4 | |
| 4 The page program | 1 | 2, 3 | |
| 5 The page to click through | 2, 3, 4 | | The PI's yes to it, then wl-xcon builds its own |
| 6 Into the camera program | 2, 3, 4 | | The build plan's Tasks 1, 8 and 12; wl-xcon's answer on the network |

## Global Constraints
- The build plan's Global Constraints hold, its commit chain included. Clean room: nobody opens, fetches or searches
  OpenIris or OpenIrisDPI material, any `CLEANROOM.md`, or wl-xgaze's `wl_xgaze/bridge.py`; the only wl-xgaze files a
  builder here opens are `docs/mockups/`, `tools/make_mockups.py` and `tests/test_mockups.py`. wl-xcon is not opened.
- **Nothing not measured is ever "off" or "calm"**, in a message, a store or a picture of the page.
- **No state ever acts**, and nothing here can switch a lamp, give a reward or change a task.
- **Every number is a setting, refused by name when missing.** The spec's ASSUMED values stand only in
  `tests/fixtures/` and `page/example.toml`, marked ASSUMED: gap 2 s, live again after 60 s, reach 5 min, pictures kept
  at 10/s, 5 sessions, first 10 min, restless hold 60 s, k = 3.
- C++ is judged set by set by a Python reference, through `xspectator_replay`, as for the signals.
- Exact colors by hex (§2.1). US English. Public repository: no names, machines or addresses.
- Never stash, never push, never run the mutation tools locally.

## Review Focus
1. **Lab time read by a browser.** Nanoseconds since 1970 pass 2^53 and lose digits silently: the message carries
   microseconds. Task 1's `test_lab_time_survives_a_browser`.
2. **A program that stopped.** With no step arriving the page must turn "not measured" by itself, not freeze on "calm".
   Task 5's `test_silence_becomes_not_measured`.
3. **A perfectly still animal's usual.** A spread of 0 would make any movement "restless". Task 3's
   `test_a_still_usual_does_not_make_everything_restless`.
4. **A usual made with other settings.** After a new model or other keypoints, old numbers mean something else. Task 3's
   `test_a_usual_of_other_settings_is_not_used`.
5. **A browser that stops reading,** or a second one opened. Task 4's `test_a_stuck_browser_costs_the_others_nothing`.

## Calls taken in this plan
1. **The look-back pictures live in the page program,** not the camera program (§4 leaves "the camera computer's
   memory"). The camera program gains no memory and no command; `past` is the page program's.
2. **The page program is Python.** It is neither real time nor on the path, and may be slow or die. The judging that runs
   beside the cameras is C++.
3. **JSON, not binary:** 20 small messages a second, read by a browser and by wl-xcon.
4. **"Outside its range for 1 minute" is judged on minute medians (the PI's yes, 2026-12-24):** each source's median over the last `hold_s` against
   the limit. An animal moves in bursts, so "every second above" would almost never hold. The usual is made of the same
   minute medians, so like is compared with like.
5. **Each source has its own usual** (each body camera's movement, and shaking), so a lost camera leaves the others judged.
6. **A signal's level is a step's highest, a confidence its lowest,** so a short lick shows its peak.

---

### Task 1: The page message

**Files:** create `docs/contracts/page-message.md`, `wl_xspectator/pagemsg.py`, `include/xspectator/page_message.hpp`,
`src/page_message.cpp`, `tools/make_golden_page.py`, `tests/golden/page-v1/`, `tests/test_page_message.py`,
`tests/cpp/page_message_test.cpp`.

**Interfaces, produces:** two JSON objects, UTF-8, keys in this order; C++ writes them, Python writes and reads them.
- `table`, on opening, on every change and once a second: `{"v":1,"kind":"table","run","table_id","step_ms":50,
  "signals":[{"name","line":"confidence"|"level"|"none"}],"states":["drowsy","restless","looking_away"],
  "cameras":[{"role","keypoints":[...],"floors":[...]}]}`. A keypoint's floor is the highest of the signals that read it,
  null for none.
- `step`: `{"v":1,"kind":"step","run","table_id","step","lab_us","signals":[[state,why,value,threshold],...],
  "states":[{"state","why","since_lab_us","from":[{"source","against","factor"}]},...]}`.
- `step` is `floor(mid_rig_ns / 50 000 000)`; `lab_us` its start in lab time, 0 unknown. `state` and `why` are the signals
  contract's codes, plus why **8 no data, 9 learning its usual**. `value` and `threshold` are null when there is none.
  `source` is a source's name (Task 3), `against` is `"sessions"`, `"today"` or null, `factor` a number or null.
- Python: `pack_table(PageTable) -> bytes`, `pack_step(PageStep) -> bytes`, `unpack(bytes) -> PageTable | PageStep`,
  `PageFormatError(ValueError)`. C++: `struct PageTable`, `struct PageStep`, `std::string pack(const PageTable&)`,
  `std::string pack(const PageStep&)`.

- [ ] **Tests first, seen to fail:** `test_every_golden_file_reads_and_writes_back_the_same` (example, every why, two states
  at once, lab time unknown, nulls); `test_lab_time_survives_a_browser` (`int(float(lab_us)) == lab_us` for 2026 and 2100);
  `test_state_2_if_and_only_if_a_why` (refused otherwise, signals and states); `test_nan_is_refused_never_written`;
  `test_a_wrong_message_is_refused_by_name` (missing key, extra key, wrong version, a row too few). C++:
  `PageMessage.WritesTheGoldenFiles`, byte for byte.
- [ ] **Write both, the contract and the golden files;** the suites pass; `make_golden_page.py --check` in `test_page_message.py`.
- [ ] **Commit:** `Define the page message, with its golden files`

### Task 2: Lines and steps (§2.2)

**Files:** create `include/xspectator/lines.hpp`, `src/lines.cpp`, `wl_xspectator/linesref.py`, `tests/test_lines.py`,
`tests/cpp/lines_test.cpp`; modify `tests/cpp/replay.cpp`, `tests/signals_replay.py` (`--steps FILE` writes the messages).

**Interfaces**
- Consumes: `SignalSet`, `Rule` (`signals.hpp`); Task 1's `PageStep`.
- Produces: `struct Line { float value; float threshold; }` (NaN for none); `class Lines { explicit Lines(const SignalSet&);
  void step(std::span<const message::Keypoint>, std::span<const std::uint8_t, 4> status, std::span<const float> features,
  std::span<Line> out) noexcept; }`; `class Steps { Steps(std::size_t signals, std::int64_t step_ns); std::optional<PageStep>
  add(const message::Record&, std::span<const Line>); }`, which returns a step once a set of a later one arrives,
  its `states` empty: the caller fills them from Task 3's `States::now()`.
- The value, by kind:

| Kind | Value | Threshold |
|---|---|---|
| `inside`, `seen`, `apart`, `moving` | lowest likelihood of the keypoints read, the reference pair included | `floor` |
| `present` | the k-th highest likelihood, k the smallest whole number ≥ share × n, at least 1 | `floor` |
| `sound` | the feature | `above` |
| `any`, `all` | of the member with the smallest value − threshold among those with a confidence; else its first sound member | that member's |

  A camera whose status is not 0, or a pair (not calibrated), gives NaN and the threshold.
- A step's state: on if any of its sets was on; else not measured, with the lowest why, if any was; else off.
  A step no set fell in is sent, not measured, why 8.

- [ ] **Tests first:** `test_cpp_and_python_agree_step_by_step` on the simulated rig with every rule kind;
  `test_present_is_under_its_threshold_exactly_when_its_condition_is_false` (shares 0.1, 0.5, 0.55, 1.0);
  `test_a_20_ms_signal_is_on_in_its_step`; `test_a_short_lick_shows_its_peak`; `test_a_skipped_step_is_no_data`;
  `test_a_lost_camera_has_no_confidence_and_says_camera`; C++ `Lines.AllocatesNothing` for `Lines::step`.
- [ ] **Implement, suites pass.** **Commit:** `Give each signal its confidence, in steps of 50 ms`

### Task 3: States and the animal's usual (§2.1, §3)

**Files:** create `include/xspectator/states.hpp`, `src/states.cpp`, `src/states_file.cpp`, `wl_xspectator/statesref.py`,
`docs/contracts/states.md`, `tests/fixtures/states/example.toml`, `tests/test_states.py`, `tests/cpp/states_test.cpp`;
modify the replay pair (`--states FILE --usual FILE`).

**Interfaces**
- Consumes: the record's keypoints, status and features; Task 1's codes.
- Produces: `StateSet load_states(const std::string& path, const message::Table&)`; `Usual load_usual(const std::string&
  path, const StateSet&)`; `void save_usual(const std::string& path, const Usual&)`, beside and renamed; `class States {
  States(const StateSet&, Usual, double rate_hz); void step(const message::Record&) noexcept; std::span<const StateNow>
  now() const noexcept; Usual close() const; }`, with `now()` in Task 1's order of states.
- **The states file.** `[drowsy]`: `ratio`, `hold_s`, and one `[[drowsy.lids]]` an eye: `camera`, `upper`, `lower`,
  `reference`, `floor`. `[restless]`: `hold_s`, `k`, `spread_least`, `today_min`, `sessions`, one `[[restless.movement]]` a
  camera: `name`, `camera`, `keypoints`, `reference`, `window_ms`, `floor`, and `shaking = true|false`.
- **Drowsy:** each measured eye's opening is upper to lower lid over the reference distance. It holds when every measured
  eye is below `ratio` for `hold_s` without a break, and ends when any has been above it for `hold_s`. No eye measured: not
  measured, lowest why.
- **Restless:** a source's per-set value is its movement (as the `moving` rule's median speed) or 10^(dB/20) of the
  `shaking` feature. Its minute value is the median over the last `hold_s`. **Limit = median + k × max(MAD, spread_least ×
  median)** of the usual's minute values. It holds when any source is above either limit, and ends when all measured
  ones are at or below both. `factor` is the minute value over that usual's median. A minute with under half its sets
  measured is not a value.
- **The usual:** "sessions" is all minute values of the last `sessions` sessions, used only with that many kept; "today"
  those of this session's first `today_min` minutes, used after them. Neither: why 9. `usual.json`:
  `{"v":1,"sessions":[{"day","sources":{"<name>":{"settings":"<sha256 of its settings and model>","minutes":[...]}}}]}`.
  A source with another settings hash does not count. A file that cannot be read is refused by name, kept as it is, and
  judging goes on with today's.
- **Looking away:** always not measured, why 5, until the stereo calibration.

- [ ] **Tests first:** `test_cpp_and_python_agree` over a script with each state; `test_a_blink_is_not_drowsy`;
  `test_hidden_lids_are_not_measured`; `test_a_burst_shorter_than_half_the_hold_is_not_restless`;
  `test_either_source_is_enough_and_is_named`; `test_with_one_camera_lost_the_others_judge`;
  `test_all_sources_out_is_not_measured`; `test_a_new_animal_is_learning_then_judged_by_today`;
  `test_four_sessions_are_not_enough_five_are`; `test_it_says_which_usual_was_passed_and_by_how_much`;
  `test_a_still_usual_does_not_make_everything_restless` (all minutes equal: 5 % above is not restless);
  `test_a_usual_of_other_settings_is_not_used`; `test_a_broken_usual_file_is_kept_and_named`;
  `test_states_never_reach_the_signals` (the records with and without states are the same bytes).
- [ ] **Implement, suites pass.** **Commit:** `Judge drowsy and restless against the animal's own usual`

### Task 4: The page program (§2.4, §4)

**Files:** create `wl_xspectator/page/__init__.py`, `store.py`, `server.py`, `source.py`, `__main__.py`, `page/example.toml`,
`docs/contracts/page-server.md`, `tests/test_page_store.py`, `tests/test_page_server.py`; modify `pyproject.toml` (extra `page`:
Pillow; packages), `wl.yaml`, `docs/dependencies.md` (Pillow's license read from its own files).

**Interfaces**
- Consumes: Task 1's `unpack`.
- Produces: `Picture(slot, set, lab_us, width, height, gray: bytes, scale, keypoints)`, the keypoints as sent (full-sensor
  px) and `scale` picture px per sensor px; `Store(settings)` with `add_message(bytes)`, `add_picture(Picture)`, `table()`,
  `steps(since: int)`, `newest()`, `past(lab_us)`; `Source`, an iterator of messages and pictures, and `FolderSource(path,
  speed)`; `write_folder(path, messages, pictures)`.
- `python -m wl_xspectator.page --config FILE --folder DIR`. The config: `bind`, `port`, `host_names`, `allow_origins`, `keep_s`, `keep_per_s`,
  `past_within_ms`, `gap_s`, `live_after_s`, `jpeg_quality`, `display_floor`, and `[signal.<name>] label, group`. All
  required but the labels; a label for no signal is refused.

| GET | Gives |
|---|---|
| `/table` | the table, each signal's label and group, `gap_s`, `live_after_s`, `display_floor` |
| `/steps` | the last minute of steps, oldest first |
| `/live` | server-sent events: `step`, `table`, and `picture` (`slot`, `set`, `lab_us`, `scale`, `keypoints`) |
| `/picture/<slot>/<set>.jpg` | that picture, or 404 |
| `/past?lab_us=N` | per slot the nearest kept picture's notice, or null when none lies within `past_within_ms` |

  Any other method is 405, any other path 404. `Access-Control-Allow-Origin` is the asking origin when it is one of
  `allow_origins`, else absent, never `*`. A request whose `Host` is not one of `host_names` is 421 (wl-xcon's condition).
- The page fetches pictures by script and draws them as `blob:`, so wl-xcon's page needs to allow this address only in
  `connect-src`.
- Memory is bounded: `keep_s × keep_per_s` pictures a camera, as JPEG; the oldest goes first. Each browser has a bounded
  queue; when full its picture notices go first, then it is disconnected, and reconnecting refills it from `/steps`.

- [ ] **Tests first:** `test_past_gives_the_nearest_picture_and_its_true_time`; `test_a_moment_not_kept_is_null_not_the_nearest`;
  `test_memory_stops_growing`; `test_a_page_opened_late_gets_the_last_minute`; `test_a_new_run_starts_the_store_over`;
  `test_a_stuck_browser_costs_the_others_nothing`; `test_nothing_but_get` (POST, PUT, DELETE: 405);
  `test_only_the_named_origins`; `test_only_its_own_host_name`; `test_every_setting_is_required_by_name`; `test_a_bad_message_is_counted_and_the_rest_go_on`.
- [ ] **Implement, suites pass, `wl-check` clean.** **Commit:** `Serve the behavior page its rows and pictures, live and past`

### Task 5: The page to click through (§2, §7)

**Files:** create `docs/mockups/behavior.html`, `behavior.js`, `behavior.css`, `console.css` and `fonts/` (copied from
wl-xgaze's `docs/mockups/`, declared under `tools:` in `wl.yaml` with `forked_from`, licenses kept), `tools/make_page_session.py`,
`tests/test_mockups.py`; modify `pyproject.toml` (dev: Playwright), `docs/dependencies.md`, `ci.yml` (a browser, required there).

**Interfaces**
- Consumes: Task 4's routes; Tasks 2 and 3's references over `simrig` and `simsound`.
- Produces: `python tools/make_page_session.py OUT` writes a folder for `FolderSource`: 3 simulated minutes with every
  state, two at once, a lost camera, a dead microphone, gaps of 1 s and 3 s, and rewards in `rewards.json`; and
  `python tools/make_page_session.py --serve`, which serves page and data together for the PI.
- "Not drinking", the eye tracker's share, the combined state, the rewards and the side column's eyes are wl-xcon's:
  here they come from the made-up session, and the page says "Mock-up: simulated animal".
- The numbers of §2.5 and §2.6 (pictures lost, age, hours left, files waiting, share not measured) are the build plan's
  Task 12 `state` answer, which wl-xcon reads; here they too come from the made-up session.
- **Drawing:** §2.1's table of colors exactly; two states as 45° stripes 7 px wide, three as three stripes; drowsy with a 1
  px `#FAF8F3` outline; rows 19 px; any state at least 2 px wide in the session strip; a gap under `gap_s` as `#6F809A` dots.

- [ ] **Tests first, in a browser at 1280 and 1920 px:** `test_nothing_overlaps_is_cut_or_crowded` (wl-xgaze's fault
  finder) and `test_the_browser_test_can_fail`; `test_only_the_labs_colors`; `test_twelve_signals_and_the_cameras_fit_1280_by_860`;
  `test_each_state_has_its_color_and_its_name`; `test_two_states_are_striped`; `test_a_1_s_gap_is_dotted_and_a_3_s_gap_is_amber`;
  `test_a_lost_camera_is_never_calm_or_off`; `test_silence_becomes_not_measured` (no step for `gap_s`);
  `test_looking_away_not_set_up_does_not_turn_the_strip_amber`; `test_a_past_picture_says_not_live_and_its_time`;
  `test_back_to_live_by_button_and_by_itself`; `test_a_moment_not_kept_says_so`; `test_an_unsure_point_is_hollow`;
  `test_unknown_lab_time_draws_no_reward_lines_and_says_so`.
- [ ] **Implement, suites pass; look at every state in screenshots at both widths.**
- [ ] **Commit:** `Show the behavior page on a simulated session`
- [ ] **The PI clicks through it.** His changes go in here; then the ask to wl-xcon (`docs/asks/wl-xcon.md` §3) names the
  contracts and this page as the thing to match.

### Task 6: Into the camera program (waits)

**Waits on** the build plan's Tasks 1 (`xcore`), 8 (the program) and 12 (`Preview`), and on:
- ~~the PI: who may see the pictures~~ **Decided 2026-12-24: only after a sign-in, inside the lab too.** wl-xcon's page asks for it. Agreed with
  wl-xcon that day: one way in, the rig's own https page signed in through wl.works; the page at the rig computer shows
  signals and no pictures. So **no pictures at the rig until XC-151 is done**, with no exception. This program checks a
  signed, short-lived token itself, against wl.works' public keys: RS256 only, with a key id;
  this service's address as its only audience; life at most 60 minutes (the PI), and a live
  stream is checked again when its token ends. The console's own token can command the rig, so
  it is never sent here. wl.works would have to issue this one (wl-xcon asks it, with XC-151). Until it answers, only the
  checking side may be built, against a made-up key. Signals, states and keypoints stay open on the lab network; no crop or
  outline of the animal goes with them. The question was: Anyone on the lab network can read the console without a sign-in today;
  live and past pictures of an animal are more than numbers. With a sign-in, the page sends the console's own token and
  this program checks it offline, as wl-xcon's `wl_xcon/signin.py` does; the page at the rig computer has no token and
  needs its own rule.
- **a name and a certificate** for the camera computer (wl-xcon's XC-151). The console opens over plain http at the rig
  and over https elsewhere, and a browser refuses plain-http data inside an https page. The network is the lab's,
  through the camera computer's own port; nothing is relayed through the task computer (wl-xcon, 2026-12-24).

**Files:** create `include/xspectator/page_thread.hpp`, `src/page_thread.cpp`, `tests/test_page_session.py`; modify
`wl_xspectator/page/server.py` (https, and the PI's rule on who may look), the
program's main, `src/preview.cpp`, `wl_xspectator/page/source.py` (`LinkSource`, over xcore's preview publisher).

**Interfaces:** `PageThread` reads the records the path published, runs `Lines`, `Steps` and `States`, and publishes
Task 1's messages; at `close` it saves the usual. `LinkSource(address)` is a `Source`.

- [ ] **Tests first:** `test_a_whole_session_reaches_the_page` (simulated, the same steps as the references);
  `test_a_dead_or_stuck_page_program_costs_no_set_and_no_frame`; `test_the_usual_is_saved_at_close_and_used_next_time`;
  `test_a_restarted_camera_program_leaves_no_data_not_calm`; the build plan's allocation test still passes.
- [ ] **Implement, suites pass.** With XA-010 done, "not due" is no gap in a step.
- [ ] **Commit:** `Feed the behavior page from a running session`
