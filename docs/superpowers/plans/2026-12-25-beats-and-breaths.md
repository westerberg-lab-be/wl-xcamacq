# Heartbeats and Breaths Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development. **The PI's process rule replaces its per-task review: a fresh builder per task, one
> whole-build review at the end, then one fix wave and a scoped re-check.** Steps use checkbox (`- [ ]`) syntax.

**Goal:** Find each heartbeat and each breath, live, from the pulse clip's and breath probe's voltages, with a time, an error and a prediction of the next, on simulated signals.

**Architecture:** The camera computer's input card gets two more channels, PULSE and BREATH. For each, one fixed filter undoes the sensor's own circuit, and a finder marks events in the result. A Python reference
is written first from the contract; the C++ must give the same events in replay, as sound and the head do today.

**Tech Stack:** C++20, Python 3 with NumPy, GoogleTest, pytest. No new dependency.

**Spec:** `docs/superpowers/specs/2026-12-25-sensor-suite-design.md`, §2 and §3. Facts and sources: `docs/research/2026-12-25-devices-pulse-breath.md`.

**Starts from:** head tracking's last commit, 1a22d35, on its way to `main`. Closes XA-027.

**Changed on 2026-12-26 (the PI):** a task may ask for any point in the beat, and both starts of a breath are found, in and out.

## Global Constraints

- Simulation only. No number for a sensor is in the code: it comes from the sensor's file (`sensors/<name>.toml`), and the example file says that nothing in it was measured.
- **A signal that is not known is never sent as known.** Every "not measured" has its reason. A missing sensor warns; the session goes on.
- Hot path: no allocation after start, no file or log writing, no lock, no unbounded loop. Every buffer is made in the constructor.
- Times are placed as sound is (`daq::sample_ns`, `delay_ms`, "by arrival" when the delay is not stated), then the sensor's delay is taken off.
- US English, public repository, no home paths or names. No timing claim without a record under `docs/measurements/`.
- Animal's rates: heart 90 to 300 a minute, breath 10 to 90 a minute. They are settings with these examples, not constants.
- **Limits, set before any result [call]:** in the simulated standard session, at least 95 % of beats and of each start of a breath are found; at most 2 % of those sent are false; 95 % of beats lie within 25 ms and of breaths within
  100 ms of the truth. 95 % of true times lie within twice the stated error, by the head's rule (90 to 99 passes).

## Review Focus

1. The sync box off or its cable out: the card reads about 0 V, which looks like a real value. Expected: not measured, by the missing barcode, within 1 s.
2. The clip falls off and lies on the chair: a flat or slowly drifting signal with hum. Expected: not measured, no invented beats.
3. A heart rate that jumps from 120 to 200 within three beats. Expected: beats still found; the prediction's error grows and says so.
4. Juice drops on the breath probe, at the reward's times. Expected: not measured from the drop until breaths are plain again; no breath made of the drop.
5. Lost blocks of samples in the middle of a beat. Expected: that beat is not sent, and later beats keep their true times.

---

### Task 1: The card's two new channels, and the sensor's file

**Files:** Modify `include/xspectator/daq.hpp`, `src/daq_file.cpp`, `src/daq_sim.cpp`, `src/sound.cpp`, `wl_xspectator/simsound.py`, `wl_xspectator/signalsref.py`, `daq/example.toml`, `docs/contracts/signals.md`. Create
`sensors/example-pulse.toml`, `sensors/example-breath.toml`, `include/xspectator/sensor.hpp`, `src/sensor_file.cpp`, `docs/contracts/beats-and-breaths.md`. Test `tests/cpp/daq_test.cpp`, `tests/cpp/sensor_test.cpp`, `tests/test_sound.py`.

**Interfaces, produced:**
- `daq::Channel` gains `pulse = 4, breath = 5`; `kChannels = 6`, names `"PULSE"`, `"BREATH"`. `DaqFacts::column` becomes `std::array<std::optional<std::uint8_t>, kChannels>`: a card's `channels` lists the four of today, and
  either, both or neither of the new two. `DaqFacts::width()` is the number listed. **The list is also the order of reading,** and may hold `"GROUND"` once: a grounded input read before the pulse so that nothing leaks into it (the sensor suite's design, §3). It is counted in `width()`, kept in the data file, and used by nothing. The data file's version becomes 2 with `width` floats a frame; version 1 is refused by name.
- `struct SensorFacts { std::string name; double gain; std::vector<double> zeros_hz, poles_hz; double delay_ms; double band_low_hz, band_high_hz; double volts_low, volts_high; }`: the sensor's circuit as real zeros and poles
  in Hz, its pure delay, the band in which it is to be undone, and the voltages at which it stops. `SensorFacts load_sensor(const std::string& path)`, throwing `SensorError` with `key()`.
- `bool barcode_alive(...)` in `sensor.hpp`: a class `BarcodeAlive(double rate_hz, double quiet_ms)` with `void block(std::span<const float> volts) noexcept` and `bool alive() const noexcept`. Alive while the line has crossed the middle
  of its range in the last `quiet_ms`. It reads no code; it only tells whether one is running.

- [ ] Write the failing tests: a card's file with 4, 5 and 6 channels loads, and one with `GROUND` first; the time of each channel's sample is by its place in the list; and with PULSE twice is refused naming `channels`; a data file of 6 channels plays back the same volts; the existing sound goldens are unchanged on a 4-channel and a 6-channel card;
  a sensor's file with a missing, unknown or negative key is refused by that key; `barcode_alive_after_a_pulse_and_not_after_quiet`.
- [ ] Run them, see them fail. Implement. Run `ctest` and `pytest tests/test_sound.py`: all pass.
- [ ] Write the contract's first part: the channels, the sensor's file, "not measured" at or below -4.90 V, and the barcode rule. Commit.

### Task 2: Simulated pulse and breath, and the Python judge

**Files:** Create `wl_xspectator/simbody.py`, `wl_xspectator/bodyref.py`, `tests/test_body.py`. Modify `docs/contracts/beats-and-breaths.md`.

**Interfaces, produced:**
- `simbody.draw(script, pulse: SensorFacts, breath: SensorFacts, daq, seconds, seed) -> Body` with `Body.volts: dict[str, ndarray]`, `Body.beats_s`, `Body.breaths_s` (the true times: the foot of each pulse wave; the start of each breath in and of each breath out).
  The script holds rate over time, rate jumps, clip off, juice drops, movement bursts, lost blocks, box off, and lamp light leaking in. The sensor's circuit is applied to the clean wave by its zeros and poles.
- `bodyref.find(volts, rate_hz, facts, settings, barcode, gaps) -> list[Event]`, `Event(time_s, error_ms, found_s, next_s, next_error_ms)`, and `bodyref.spans(...)`, the stretches that are not measured with their `Why`.

**The method, which the contract states in full:**
1. Average the card's samples down to 1000 a second (mean of whole groups).
2. Undo the sensor: one linear-phase target (low-pass at `band_high_hz`, high-pass at `band_low_hz`) divided by the circuit's response, made into a FIR of odd length L at load, by least squares on a fixed frequency grid. Its delay is the target's, (L - 1) / 2 samples, and
  is taken off with `delay_ms`. A sensor that cannot be undone within 5 % over its band is refused at load.
3. **Beat:** its time is the foot, where the tangent at the steepest rise meets the lowest value before it. A rise counts when it is over half the median of the last eight rises, and later than the shortest beat allowed after the last.
4. **Breath:** the temperature falls when air goes in and rises when it goes out. `breath_in` is where the fall starts and `breath_out` where the rise starts, by the same rule on the signal and on the turned signal, with the breath's own limits. They take
   turns: two of a kind in a row mean that one was missed, and the second is sent with that mark. Each kind has its own stated error, since the probe may warm more slowly than it cools.
5. **Error stated:** from the noise of the signal in the last quiet stretch, divided by the slope, together with the sensor's delay's own error from its file (`delay_error_ms`, a required key added in this task).
6. **Any point of the next beat:** `at(phase)`, phase from 0 to below 1, is the next beat's predicted foot plus `phase` times the median of the last five intervals; also for the beat now running, when that time is still to come. Its error is the root mean square of what the last
   ten predictions missed at that phase (between two feet the true phase is by even division). Before ten, no prediction is sent. **Phase 0 is the foot of the pulse at the ear, not the heart's contraction,** which comes earlier by a time that is not known for our animals and is stated nowhere as known.
7. **Not measured, with its reason:** card lost; sentinel; no barcode; `flat` (no rise in the longest beat allowed); `clipped` (at `volts_low` or `volts_high`); `unsteady` (three of the last eight intervals outside the allowed rates); `starting` (fewer than eight events since the last gap).

**Added after Task 1 (2026-12-26):**
- **A sensor's circuit may have complex poles:** the key `pole_pairs_hz`, a list of `[real, imaginary]` in Hz with a real part below 0 and an imaginary part above 0, each standing for the pair. The pulse clip's published circuit has one (-1.47 and 2.32 Hz, COMPUTED in Task 1's report). In both languages, the contract and
  `sensors/example-pulse.toml`, which then describes that circuit. The key may be left out.
- **Refused at load, by the key:** `GROUND` in the list but not right before `PULSE`; a card with `PULSE` or `BREATH` whose range does not reach below -5.0 V, since "not measured" would lie at its edge.
- **Python gets** the sensor file's reader and `BarcodeAlive`, judged against the C++ ones on the same input; `simbody` draws a running time code with the box's real pattern (it rests 800 ms of each second).

- [ ] Write the failing tests, one for each line of Review Focus, one for each reason in 7, `test_the_standard_session_keeps_its_limits` (10 min, 20 seeds, the Global Constraints' limits), and
  `test_the_circuit_is_undone`: at 90, 120, 180, 240 and 300 beats a minute the mean foot moves by less than 5 ms, and by more than 20 ms between 120 and 180 with the undoing turned off.
- [ ] See them fail. Implement `simbody`, then `bodyref`. Never change a limit to pass: if one is missed, stop and report it.
- [ ] Commit.

### Task 2b: A beat told sooner (added 2026-12-26, after Task 2's numbers)

Task 2 keeps every limit, but its linear-phase filter waits 700 ms, so a beat is told 0.85 s after its foot and the next foot still to come is 2 to 5 beats on. A task that asks for a point in the beat needs the next beat from the one just past.

- **The filter gets a wait of its own,** `wait_ms` in the settings, instead of (L - 1) / 2: the fixed FIR looks `wait_ms` ahead and as far back as it needs. Its target below the band is a causal high-pass (its shift of slow waves is accepted, since the foot is made by the high ones), above the band the low-pass of today.
- **Limits, set before any result [call]:** all of the Global Constraints, unchanged; the mean foot moves by less than 5 ms from 90 to 300 a minute (Task 2's limit); **half of the beats are told within 250 ms of their foot, 95 % within 350 ms, at 120 a minute;** the next foot still to come is then the next or the one after.
- **Breaths** use the same way of building the filter; they are told no later than today.
- **Also taken from Task 2's report:** the breath sensor's file may give breaths out their own `delay_out_ms` and `delay_out_error_ms` (left out, they are those of breaths in); `delay_error_ms` is defined as the whole scatter against a trusted sensor, and the contract says that the stated error stands on it.

### Task 3: The same in C++

**Files:** Create `include/xspectator/body.hpp`, `src/body.cpp`, `tests/cpp/body_test.cpp`. Modify `tests/cpp/replay.cpp`, `tests/test_body.py`, `CMakeLists.txt`.

**Interfaces, produced:**
```cpp
enum class BodyKind : std::uint8_t { beat = 1, breath_in = 2, breath_out = 3 };
enum class BodySensor : std::uint8_t { pulse, breath };
enum class BodyWhy : std::uint8_t { none, card, sentinel, no_barcode, flat, clipped, unsteady, starting };
struct BodyEvent { BodyKind kind; std::uint64_t number; std::int64_t time_ns, found_ns; float error_ms;
                   std::optional<std::int64_t> next_ns; float next_error_ms; float period_ms; bool by_arrival, one_missed; };
struct Predicted { std::int64_t time_ns; float error_ms; };
class Body {  // one for the pulse, one for the breath
 public:
  Body(BodySensor sensor, const daq::DaqFacts&, const SensorFacts&, const BodySettings&);
  std::span<const BodyEvent> block(const daq::Block&) noexcept;  // the events this block completed; it feeds a BarcodeAlive of its own, sample by sample
  BodyWhy why() const noexcept;   // none while measured
  std::optional<Predicted> at(double phase, std::int64_t after_ns) const noexcept;  // the first such moment after `after_ns`
  void lost() noexcept;           // the card is gone
};
```
- [ ] Failing tests: C++ and Python give the same events and spans on every scripted session, times within 0.05 ms; blocks of 1, 7, 500 and 5000 frames give the same events; no allocation after the constructor (`allocations.hpp`); a `Body` for a card without that channel is refused.
- [ ] Implement, run `ctest` and `pytest tests/test_body.py`, commit.

### Task 4: The message, the saved file and the console's line

**Files:** Create `include/xspectator/body_message.hpp`, `src/body_message.cpp`, `wl_xspectator/bodymsg.py`, `docs/contracts/body-message.md`, `tests/test_body_message.py`, golden files. Modify `tests/cpp/replay.cpp`.

**Interfaces, produced:** one fixed 64-byte message per event or change of `why` (kind, number, time on the lab clock, when found, error, next, its error, the period, why, flags), with version and checksum by the rules of `signals-message.md`; `encode` and `decode` in both languages. The
session's file `body.bin` is the same messages in order, after a header naming the sensors' files with their SHA-256. A second finding made later goes into a folder of its own, never over this one (wl-xsavefile's rule). The channel's name and number are in the header.

- [ ] Failing tests: golden bytes in both languages; every field out of range refused; `body.bin` cut short is read up to its last whole message and says so. Implement, commit.

**Added after Task 3 (2026-12-26):**
- **No prediction from an input that has stopped:** `Body::at(phase, after_ns)` and the reference's `at` answer none when `after_ns` is later than the last sample taken by more than the longest interval allowed (60 s / `slowest`), the time after which silence would be `flat`. `lost()` stays the way to say so at once. In the contract, with a test in both languages.
- **The first state is written too:** a session's file begins with a message saying `why` at its start (`card`), so that no stretch is without a reason.
- **An event is never written after a change that makes it unmeasured, of the same millisecond:** events first, then `unsteady`. A reader who goes by the order never finds an event inside an unmeasured stretch.
- **The lab clock not known** is said in the message as elsewhere (`lab_us` 0 in the page's messages), never by a made-up time.

### Task 5: The record and the documents

**Files:** Create `tools/measure_body.py`, `docs/measurements/simulation/2026-12-26-beats-and-breaths.md`. Modify `docs/backlog.md`, `docs/CHECKPOINT.md`, `docs/asks/` (what wl-xcon must take: the message, and a line "heart" and "breath" for the behavior page, its look is approved, 2026-12-26).

- [ ] The record states, for steady, rising and restless simulated animals: found, false, time error, the prediction's error, how long after its foot a beat is known, the share not measured. It names the machine and says that no real sensor was involved.
- [ ] **Added after Task 4 (2026-12-26): `body.bin` keeps the settings it was made with.** Its header carries every number of `BodySettings` for each sensor, so that a file says by itself how its beats were found. No such file exists yet, so the format's version stays 1. Tests in both languages, golden files made anew.
- [ ] **Uneven arrival is measured:** the card's blocks arriving late by a random 0 to 5 ms (ASSUMED) and once by 50 ms; what that does to a beat's time error and to its stated error. If a limit is missed, the record says so and a backlog line asks for the cure; the limit is not moved.
- [ ] **Backlog lines** for what is not built: the queue to the writing thread, the transport of the message, the clocks' drift in the lab time's error, and the behavior page's two rows. Closes XA-027. The next free ID here is XA-036 (XA-033 to XA-035 are taken on `page-head`, on its way to `main`).
- [ ] `docs/asks/` for wl-xsavefile too: `body.bin`, its folder, and that a finder made anew in a session needs a new `run` and folder. `publishes` in `wl.yaml`.
- [ ] Full checks: Mac, Linux, sanitizers. Commit. Then the whole-build review.

### Task 6: A late block moves nothing (added 2026-12-26, after Task 5's numbers)

A block's arrival alone placed its samples, so one block held up by 50 ms moved a beat by up to 50 ms, still stated as within 5. The card counts its samples evenly; the arrivals only say where that count lies on the program's clock.

**Interface:** `SampleClock` in `include/xspectator/sample_clock.hpp`, no allocation, no lock: `std::int64_t place(const daq::Block&)` gives the placed time of the block's last frame, the others are counted back from it by the rate; `void restart()`.
- For each block, o = its arrival less the time its last frame has by the count (frame number / rate). No block can arrive too early, so **the least o tells the truth best:** kept = min(o, kept + 100 ppm of the time since the last block). 100 ppm is what two clocks may differ [ASSUMED; the card's sheet gives less].
- A gap in the count changes nothing. `lost()`, a count that begins again, or a block earlier than expected restart it. Placed times never go back.
- The card's `delay_ms` is taken off as before. `Body` uses it; **sound does not yet**, since its rule is in a contract and in golden files: XA-040 keeps that part.

**Limits, set before any result [call]:** with blocks 0 to 5 ms late, every limit of the standard session holds; after the first second a single block 50 ms late moves no event by more than 1 ms; with the card's clock 100 ppm fast or slow over ten minutes no event is off by more than 2 ms more than without; with even arrival every event is where it was, within 0.05 ms.

- [ ] Failing tests for each limit and each restart, in C++ with a block's arrival made uneven (the reference has no blocks). See them fail. Implement. The contract's lines on lateness and the record are brought up to date, with the old numbers kept beside the new. Commit.

### Task 7: A short break costs little (added 2026-12-26, after Task 5's numbers)

After every break the finder waits for eight new events of each kind. For a restless animal that was most of the 14.6 % of the time with no pulse measured, and a drop of juice every few seconds, as a task gives, would leave no breath measured at all.

- **What was usual is kept over a short break:** after `flat`, `unsteady`, `clipped`, `sentinel` or a gap of at most `keep_s` (settings; 30 s in the tests [ASSUMED]) the usual rises, intervals and noises of before are kept, for each kind. The first new rises are judged by them; **the second one in line with them, in height and in the interval between, is sent,** and `starting` ends. The first is not sent.
- **Not in line** (either out of the bounds the finder already uses): the kept values are dropped and eight are waited for, as today. Longer breaks, a start, `lost()` and a clock not believed: as today.
- The clip may have been put back differently: heights are therefore renewed as the new ones come, by the rule in place.

**Limits, set before any result [call]:** every limit of the standard session holds, on the tests' seeds and on 20 not used before; false events in the restless session are no more than before Task 7 (2.24, 2.15 and 1.77 %); a clip that comes back at half or twice its height sends nothing false; C++ and Python agree as in Task 3. **Reported without a limit:** the share measured and found in the restless session, and for breaths with juice on the probe every 5, 10, 20 and 40 s.

**Decided after the first numbers (2026-12-26).** "Second in line" missed the limit on false events of a restless animal, which was not moved to fit; it was put to the PI, with the numbers of 40 sessions:
- **Beats: from the fourth in line** (the PI, 2026-12-26: 88.5 % found and 2.15 % false, against 85 and 2.1 from the eighth, 91 and 2.4 from the second).
- **Breaths: from the second in line** [call]: false ones 2.25 and 1.96 % (in), 1.79 and 1.32 (out), against 2.15, 1.99, 1.77, 1.35 before, on two sets of 20 sessions: no difference that can be told from chance.
- **It is a setting,** `after_break` (2 to 8), for each sensor, beside `keep_s`, and is kept in `body.bin` with the others. The first real recordings settle it.
- **Drops of juice taken for breaths:** `slowest` for breath is 15 a minute in the tests' settings and the examples, not 10. That alone does not cure it (drops every 4 s would pass): XA-041.

- [ ] Failing tests, in both languages, for each line. See them fail. Implement in the reference, then in C++. Contract, record (old numbers beside new), commit.

## What this does not do
No sensor's true delay (bench test A), no heart rate from radar or cameras (XA-020, XA-021), no stimulus timed to a beat, no page line: the PI approved its look on 2026-12-26 (`docs/mockups/sketches/`), and it is built after this.
