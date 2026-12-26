# Heartbeats and breaths (contract, version 1)

How the pulse clip's and the breath probe's voltages become heartbeats and breaths (the plan:
`docs/superpowers/plans/2026-12-25-beats-and-breaths.md`; the design: `docs/superpowers/specs/2026-12-25-sensor-suite-design.md`).
This first part holds the channels, the sensor's file, "not measured" and the time code's test. How beats and breaths are
found comes with the task that builds it.

- **Its readings:** C++ `include/xspectator/daq.hpp` and `sensor.hpp`.
- **Simulation only.** No clip, no probe and no card has been measured, and none is ordered.

## The channels

`PULSE` and `BREATH` are two inputs of the acquisition card beside sound's (`signals.md`, "The acquisition card"): the sync
box's voltages for the pulse clip and the breath probe. A card lists either, both or neither. One that is not listed is a
sensor that is not there: never a number, and never "calm".

**Their times** are the frame's, as sound's are (`signals.md`, "Placing samples in time"): one time for every channel of a
frame, by arrival alone until the card's delay is stated. The order of reading within a frame, less than one sample's time,
is in no placed time. The sensor's own `delay_ms` is then taken off.

## The sensor's file

`sensors/<name>.toml`, one for the pulse's sensor and one for the breath's, read by `load_sensor`. **Every number of a sensor
comes from here**; none is in the code. Every key is required, and no other is allowed. **A key that is missing, unknown,
negative or otherwise wrong is refused by name.** Every number is 0 or more, the voltages too.

| Key | Holds |
|---|---|
| `name` | the sensor's name |
| `gain` | volts for one unit of what it feels, as the response below states it; above 0 |
| `zeros_hz` | the circuit's zeros, real, Hz; may be empty |
| `poles_hz` | its poles, real, Hz, each above 0; may be empty |
| `delay_ms` | the constant delay from the sensor to the card's input, the box and its filter included |
| `band_low_hz`, `band_high_hz` | the band in which the circuit is to be undone; low below high |
| `volts_low`, `volts_high` | where the sensor's output stops, as the card reads it; low below high |

**The circuit's response** at f Hz, with j the imaginary unit:

    H(f) = gain x product over zeros z of (1 + jf / z) / product over poles p of (1 + jf / p)

and for a zero at 0 Hz the factor is jf, f in Hz. So `gain` is the response at 0 Hz when no zero is there. `delay_ms` is not
in H. The output's resting voltage is not in the file.

**What it cannot say: a pair of complex poles.** The PulseSensor's schematic of 2012 (its maker's, read 2026-12-26) has one, at
-1.47 ± 2.32j Hz (COMPUTED). The nearest three real poles move the basic wave by 28 ms between 120 and 180 beats a minute
where the schematic's circuit moves it by 50 ms, and at 90 a minute the two differ by 37 ms (COMPUTED). So a real clip of that
kind cannot be undone from this file as it is.

**The two examples,** `sensors/example-pulse.toml` and `sensors/example-breath.toml`, are for simulation and tests. **Nothing
in them was measured**; each number says where it is from. The pulse's circuit is the three real poles above, not the
PulseSensor's own.

## Not measured

The sync box sends -5.0 V for "not measured". **`PULSE` or `BREATH` at or below -4.90 V is not measured**; it is never a
pulse or a breath. The card's range must therefore reach -5.0 V with room below it, as ±10 V does; a card's file with a
narrower range is not refused for it.

## Whether the time code is running

With the box off or its cable out the card reads about 0 V, which looks like a real value. `BARCODE_RAW` tells them apart:
the box's time code always runs. `BarcodeAlive(rate_hz, quiet_ms)` takes that channel's samples in order, and nothing else
of a frame. It reads no code.

- **The line's range** is the lowest and highest volts seen. It counts only once it spans 1.0 V (`kBarcodeSwingV`, ASSUMED: the
  box's line is 5 V logic, and an input with no code on it is to stay well below 1 V).
- **A crossing** is a sample on the other side of the range's middle from the sample before it, the range taken with that
  sample in it.
- **Alive** from a crossing until `Q = ceil(quiet_ms * rate_hz / 1000)` samples have come after it without another.
- At each Q samples without a crossing the range starts afresh from the last sample, so one spike does not hide the code for good.
- Before the first crossing it is not alive. A sample that is no number counts as one without a crossing.
- Samples that never came are not seen here: whoever feeds it says when the card is lost.

**`quiet_ms` is a setting.** The box sends one code of 200 ms each second (wl-sync, `wl_sync/barcode.py` at 2024364, read
2026-12-26), so its line rests for 800 ms at a time: a shorter `quiet_ms` would call a running code dead. To be not measured
within 1 s of the box going off, it is at most 1000.

**What it does not tell:** that the pulse's or the breath's own cable is in, or an open input whose hum swings more than 1 V.
