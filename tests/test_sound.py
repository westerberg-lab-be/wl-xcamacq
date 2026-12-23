"""Sound features and the acquisition card (`docs/contracts/signals.md`): the simulated card (`wl_xspectator.simsound`),
the −5.0 V sentinel, the features' numbers, and placing sound by arrival. C++'s `Sound` runs through `xspectator_replay`
over the card's data file as `FileDaq` plays it; the Python judge (`signalsref.SoundRef`) must give the same numbers,
and the signals on them the same states (tests/signals_replay.py)."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

import signals_replay as rp
from wl_xspectator import signalsref, simrig, simsound

ROOT = Path(__file__).resolve().parent.parent
F = {name: i for i, name in enumerate(signalsref.FEATURES)}
ON, OFF, NM = 1, 0, 2
TOLERANCE_DB = 1e-3  # numpy's FFT and pairwise sums against C++'s Goertzel and running sums


def _run(*events, seconds=2.0) -> simrig.SimRun:
    return simrig.draw(simrig.Script(events), rp.SMALL_RIG, seconds, 7)


def _sound(tmp_path, run, sounds=(), signal_file=rp.SIGNALS, facts=rp.SMALL_DAQ, lag_ns=0, lag_ms=40.0):
    """C++ and Python over the run with its card drawn: C++'s features and states, and the judge's features."""
    data = rp.write_card(tmp_path, run, sounds, facts=facts, lag_ns=lag_ns)
    inputs = rp.inputs_of(run)
    said, _, signal_set, table = rp.both(tmp_path, signal_file, run, inputs, data, lag_ms)
    judged, by_arrival = rp.sound_ref(data, signal_set.sound, inputs)
    _same_features(said.features, judged)
    assert np.array_equal(said.by_arrival, by_arrival)
    return said, judged, list(table.signals)


def _same_features(cpp: np.ndarray, python: np.ndarray) -> None:
    assert np.array_equal(np.isnan(cpp), np.isnan(python)), "C++ and Python measure different sets"
    both = ~np.isnan(cpp)
    assert np.abs(cpp[both] - python[both]).max(initial=0) <= TOLERANCE_DB


def _sets(run, start_s, end_s, margin_s=0.0):
    """The sets whose whole sound window (10 ms either side of the exposure) lies in [start_s, end_s)."""
    t = (run.first_trigger + np.arange(run.sets)) / run.rate_hz
    return (t - 0.010 >= start_s + margin_s) & (t + 0.002 + 0.010 < end_s - margin_s)


def test_the_sentinel_is_not_measured(tmp_path):
    """MIC at −5.0 V for 1 s: its features are NaN, the sound signals on them say "sound input" (4), and MIC2's
    features are still measured."""
    run = _run(simrig.Event("mic_off", 0.5, 1.5, channel="MIC"))
    said, _, names = _sound(tmp_path, run, (simsound.Tone("MIC2", 0.0, 2.0, 900.0, 0.1),))
    dead = _sets(run, 0.5, 1.5)
    assert dead.sum() >= 95
    for name in ("level_left", "band1_left", "side", "loudness"):
        assert np.isnan(said.features[dead, F[name]]).all(), name
    for name in ("level_right", "band1_right"):
        assert np.isfinite(said.features[dead, F[name]]).all(), name
    for signal in ("lick_heard", "voice", "loud_noise", "voice_left"):
        assert (said.state[dead, names.index(signal)] == NM).all() and (said.why[dead, names.index(signal)] == 4).all()
    alive = _sets(run, 0.001, 0.5) | _sets(run, 1.5 + 0.020, 2.0)  # measured again once 20 ms out of the band
    assert np.isfinite(said.features[alive, F["level_left"]]).all()


def test_a_clipped_sound_is_not_the_sentinel(tmp_path):
    """A loud burst clipped at −5.0 V for 5 ms, less than the 20 ms hold: it is measured, and loud."""
    run = _run()
    burst = simsound.Burst("MIC", 1.0, 1.005, -9.0)
    said, _, _ = _sound(tmp_path, run, (burst,))
    channel = run.channels["MIC"]
    at = np.flatnonzero(channel == -5.0)
    assert 18 <= len(at) <= 21, "the sync box clipped the burst at −5.0 V for 5 ms"
    near = _sets(run, 0.9, 1.1)
    assert np.isfinite(said.features[near]).sum(axis=1).min() >= 7  # all but band 2's two
    hit = near & (np.abs((run.first_trigger + np.arange(run.sets)) / run.rate_hz - 1.0) < 0.005)
    assert (said.features[hit, F["level_left"]] > -10).all()


def test_a_sentinel_held_just_short_of_the_hold_is_sound_and_just_over_is_not(tmp_path):
    """At the edge of `sentinel_hold_ms`: 19 ms in the band is measured, 21 ms is not."""
    for held_ms, measured in ((19, True), (21, False)):
        run = _run(simrig.Event("mic_off", 1.0, 1.0 + held_ms / 1000, channel="MIC"))
        said, _, _ = _sound(tmp_path / str(held_ms), run)
        hit = _sets(run, 0.97, 1.05) & ((run.first_trigger + np.arange(run.sets)) / run.rate_hz > 0.995)
        assert hit.any()
        assert np.isfinite(said.features[hit, F["level_left"]]).all() == measured, held_ms


def test_side_says_which_mic_is_louder(tmp_path):
    """The left 6 dB louder gives `side` 6 ± 0.1 dB, and `loudness` the left's level."""
    run = _run()
    ratio = 10 ** (6 / 20)
    said, _, _ = _sound(tmp_path, run, (simsound.Tone("MIC", 0.5, 1.5, 440.0, 0.2),
                                        simsound.Tone("MIC2", 0.5, 1.5, 440.0, 0.2 / ratio)))
    inside = _sets(run, 0.5, 1.5)
    assert np.abs(said.features[inside, F["side"]] - 6).max() <= 0.1
    assert np.array_equal(said.features[inside, F["loudness"]], said.features[inside, F["level_left"]])
    quiet = _sets(run, 1.6, 2.0)
    assert np.abs(said.features[quiet, F["side"]]).max() < 3  # noise alike on both


def test_a_tone_in_band1(tmp_path):
    """A sine of amplitude A inside band 1 gives band power 10·log10(A²/2) ± 0.5 dB; band 1 of the other mic stays at
    the noise's."""
    run = _run()
    amplitude = 0.3
    said, judged, _ = _sound(tmp_path, run, (simsound.Tone("MIC", 0.5, 1.5, 900.0, amplitude),))
    inside = _sets(run, 0.5, 1.5)
    want = 10 * math.log10(amplitude**2 / 2)
    assert np.abs(said.features[inside, F["band1_left"]] - want).max() <= 0.5
    assert np.abs(judged[inside, F["band1_left"]] - want).max() <= 0.5
    assert (said.features[inside, F["band1_right"]] < want - 40).all()


def test_a_tone_outside_band1_is_not_in_it(tmp_path):
    run = _run()
    said, _, _ = _sound(tmp_path, run, (simsound.Tone("MIC", 0.5, 1.5, 150.0, 0.3),))
    inside = _sets(run, 0.5, 1.5)
    assert (said.features[inside, F["band1_left"]] < 10 * math.log10(0.3**2 / 2) - 10).all()
    assert (said.features[inside, F["level_left"]] > -15).all()


def test_shaking_is_the_accelerometer_above_its_high_pass(tmp_path):
    """Shaking stands far above the accelerometer's noise. A window of 22 ms holds a quarter of a 12 Hz sway, so the
    number is that quarter's power above its mean, not the sway's: only DC lies below 5 Hz at that window's bins."""
    run = _run(simrig.Event("shake", 0.5, 1.5))
    said, _, _ = _sound(tmp_path, run)
    inside, still = _sets(run, 0.5, 1.5), _sets(run, 1.6, 2.0)
    assert (said.features[still, F["shaking"]] < -55).all()
    assert (said.features[inside, F["shaking"]] > said.features[still, F["shaking"]].max() + 25).all()
    assert (said.features[inside, F["shaking"]] <= 10 * math.log10(simsound.SHAKE_V**2 / 2) + 0.5).all()


def test_licking_seen_or_heard(tmp_path):
    """The fixture's `licking`, an `any` of `tongue_seen` and `lick_heard`: on when the tongue is seen (with no sound)
    and when licking is heard (with no tongue), and off otherwise."""
    run = _run(simrig.Event("tongue", 0.3, 0.7), seconds=2.0)
    said, _, names = _sound(tmp_path, run, (simsound.Tone("MIC", 1.2, 1.6, 900.0, 0.1),))
    licking, seen, heard = (said.state[:, names.index(n)] for n in ("licking", "tongue_seen", "lick_heard"))
    t = (run.first_trigger + np.arange(run.sets)) / run.rate_hz
    first, second = (t >= 0.32) & (t < 0.7), (t >= 1.2) & (t < 1.6)
    assert (seen[first] == ON).all() and (heard[first] == OFF).all() and (licking[first] == ON).all()
    assert (heard[second] == ON).all() and (seen[second] == OFF).all() and (licking[second] == ON).all()
    quiet = ((t >= 0.85) & (t < 1.1)) | (t >= 1.75) & (t < 1.95)
    assert (licking[quiet] == OFF).all()


def test_cpp_and_python_agree_on_sound_features(tmp_path):
    """Twenty seconds of tones in and out of the bands, bursts, a dead mic each side and shaking, at the small card's
    rate and in blocks that do not divide a set: every feature of every set within 1e-3 dB, NaN in the same places."""
    run = simrig.draw(simrig.Script((simrig.Event("mic_off", 3.0, 4.2, channel="MIC"),
                                     simrig.Event("mic_off", 9.0, 9.5, channel="MIC2"),
                                     simrig.Event("shake", 5.0, 8.0))), rp.SMALL_RIG, 20.0, 9)
    sounds = (simsound.Tone("MIC", 1.0, 2.5, 900.0, 0.1), simsound.Tone("MIC2", 2.0, 6.0, 1450.0, 1.0),
              simsound.Tone("MIC", 10.0, 12.0, 120.0, 4.0), simsound.Burst("MIC2", 13.0, 13.004, -9.0),
              simsound.Burst("MIC", 14.0, 14.1, 7.0))
    data = rp.write_card(tmp_path, run, sounds, block_frames=37)
    inputs = rp.inputs_of(run)
    said, _, signal_set, _ = rp.both(tmp_path, rp.SIGNALS, run, inputs, data)
    judged, _ = rp.sound_ref(data, signal_set.sound, inputs)
    _same_features(said.features, judged)
    assert np.isnan(said.features[:, F["level_left"]]).sum() > 100
    assert (np.isfinite(said.features).sum(axis=0) > 1000).sum() == 7  # all but band 2's


def test_sound_is_placed_by_arrival_until_the_delay_is_known(tmp_path):
    """Blocks that arrive 30 ms after their last sample: with no `delay_ms` the record says "by arrival" and every
    sound lands 30 ms late; with the delay stated it lands where it was, as with no lag at all."""
    run = _run()
    tone = (simsound.Tone("MIC", 1.0, 1.3, 900.0, 0.1),)
    exact, _, _ = _sound(tmp_path / "exact", run, tone)
    late, _, _ = _sound(tmp_path / "late", run, tone, lag_ns=30_000_000, lag_ms=80.0)
    stated, _, _ = _sound(tmp_path / "stated", run, tone, facts=simsound.DaqFacts(
        rp.SMALL_DAQ.name, rp.SMALL_DAQ.rate_hz, rp.SMALL_DAQ.volts, rp.SMALL_DAQ.channels, 30.0),
        lag_ns=30_000_000, lag_ms=80.0)
    assert exact.by_arrival.all() and late.by_arrival.all() and not stated.by_arrival.any()
    heard = F["band1_left"]
    onset = {name: int(np.flatnonzero(s.features[:, heard] > -40)[0]) for name, s in
             (("exact", exact), ("late", late), ("stated", stated))}
    assert onset["late"] - onset["exact"] == 3  # 30 ms at 100 sets a second
    assert onset["stated"] == onset["exact"]
    both = ~np.isnan(exact.features) & ~np.isnan(stated.features)
    assert np.allclose(exact.features[both], stated.features[both], atol=TOLERANCE_DB)


# ---- The simulated card and its files -------------------------------------------------------------------------------


def test_simsound_draws_what_the_script_says():
    run = _run(simrig.Event("mic_off", 0.5, 0.6, channel="MIC2"), simrig.Event("shake", 1.0, 1.2))
    channels = simsound.draw(run.script, rp.SMALL_DAQ, 2.0, 4, (simsound.Tone("MIC", 1.5, 1.6, 500.0, 2.0),
                                                                 simsound.Burst("MIC", 1.8, 1.9, 7.0)))
    t = np.arange(len(channels["MIC"])) / rp.SMALL_DAQ.rate_hz
    quiet = (t < 0.4)
    assert set(channels) == set(simsound.CHANNELS) and all(c.dtype == np.float32 for c in channels.values())
    assert abs(channels["MIC"][quiet].std() - simsound.NOISE_V) < 0.0002
    assert np.abs(channels["MIC2"][(t >= 0.5) & (t < 0.6)] + 5.0).max() < 0.005
    assert abs(channels["ACC"][(t >= 1.0) & (t < 1.2)].std() - simsound.SHAKE_V / math.sqrt(2)) < 0.02
    assert abs(channels["MIC"][(t >= 1.5) & (t < 1.6)].max() - 2.0) < 0.01
    assert channels["MIC"][(t >= 1.8) & (t < 1.9)].max() == simsound.SYNC_BOX_V  # clipped by the sync box
    assert (channels["BARCODE_RAW"] == 0).all()
    again = simsound.draw(run.script, rp.SMALL_DAQ, 2.0, 4)
    other = simsound.draw(run.script, rp.SMALL_DAQ, 2.0, 5)
    assert np.array_equal(again["ACC"], simsound.draw(run.script, rp.SMALL_DAQ, 2.0, 4)["ACC"])
    assert not np.array_equal(again["ACC"], other["ACC"])


def test_the_card_clips_at_its_own_range():
    facts = simsound.DaqFacts("narrow", 4000.0, (-1.0, 1.0), simsound.CHANNELS)
    channels = simsound.draw(simrig.Script(), facts, 0.5, 1, (simsound.Tone("MIC", 0.0, 0.5, 100.0, 3.0),))
    assert channels["MIC"].max() == 1.0 and channels["MIC"].min() == -1.0


def test_fill_puts_the_channels_in_the_run():
    run = _run(seconds=0.5)
    assert run.channels == {}
    channels = simsound.fill(run, rp.SMALL_DAQ, 3)
    assert run.channels is channels and len(channels["MIC"]) == round(0.5 * rp.SMALL_DAQ.rate_hz)


@pytest.mark.parametrize("sound, says", [
    (simsound.Tone("SPEAKER", 0.0, 1.0, 100.0, 1.0), "channel"),
    (simsound.Tone("MIC", 1.0, 0.5, 100.0, 1.0), "times"),
    (simsound.Burst("BARCODE_RAW", 0.0, 1.0, 1.0), "channel"),
])
def test_a_wrong_sound_is_refused(sound, says):
    with pytest.raises(ValueError, match=says):
        simsound.draw(simrig.Script(), rp.SMALL_DAQ, 1.0, 1, (sound,))


def test_the_example_card_file_reads():
    facts = simsound.load_daq(ROOT / "daq" / "example.toml")
    assert facts == simsound.DaqFacts("example", 50000.0, (-10.0, 10.0), ("MIC", "MIC2", "ACC", "BARCODE_RAW"), None)


@pytest.mark.parametrize("key", ["name", "rate_hz", "volts", "channels"])
def test_a_missing_key_in_a_card_file_is_named(tmp_path, key):
    text = "\n".join(line for line in (ROOT / "daq" / "example.toml").read_text().splitlines()
                     if not line.startswith(key + " ="))
    (tmp_path / "card.toml").write_text(text)
    with pytest.raises(simsound.DaqError) as refused:
        simsound.load_daq(tmp_path / "card.toml")
    assert refused.value.key == key


@pytest.mark.parametrize("line, key", [
    ("gain = 2", "gain"), ("delay_ms = -1", "delay_ms"), ("delay_ms = true", "delay_ms"),
])
def test_a_wrong_key_in_a_card_file_is_named(tmp_path, line, key):
    (tmp_path / "card.toml").write_text((ROOT / "daq" / "example.toml").read_text() + line + "\n")
    with pytest.raises(simsound.DaqError) as refused:
        simsound.load_daq(tmp_path / "card.toml")
    assert refused.value.key == key


def test_the_card_data_file_round_trips_and_places_its_blocks(tmp_path):
    samples = np.arange(4 * 25, dtype=np.float32).reshape(25, 4)
    data = simsound.DaqData(rp.SMALL_DAQ, 10, 1_000, 2_000, samples)
    simsound.write(tmp_path / "card.xsdq", data)
    back = simsound.read(tmp_path / "card.xsdq")
    assert back.facts == data.facts and (back.block_frames, back.start_ns, back.lag_ns) == (10, 1_000, 2_000)
    assert np.array_equal(back.samples, samples)
    first, frames, arrived = back.blocks()
    assert list(first) == [0, 10, 20] and list(frames) == [10, 10, 5]
    assert list(arrived) == [1_000 + 2_000 + math.floor(j * 1e9 / 4000) for j in (9, 19, 24)]
    placed = back.placed()
    assert placed[9] == arrived[0] and placed[0] == arrived[0] - math.floor(9 * 1e9 / 4000)
    assert (np.diff(placed) > 0).all()


@pytest.mark.parametrize("field, damage", [
    ("magic", lambda b: b"Y" + b[1:]),
    ("version", lambda b: b[:4] + b"\x02" + b[5:]),
    ("samples", lambda b: b[:-3]),
])
def test_a_damaged_card_data_file_is_refused_by_name(tmp_path, field, damage):
    data = simsound.DaqData(rp.SMALL_DAQ, 10, 0, 0, np.zeros((20, 4), np.float32))
    with pytest.raises(simsound.DaqError) as refused:
        simsound.decode(damage(simsound.encode(data)))
    assert refused.value.key == field


def test_placed_times_never_go_back():
    """Blocks that arrive closer together than their samples were taken: each time is at least 1 ns after the last."""
    placed = signalsref.placed_ns([1_000_000, 1_000_100], [4, 4], 1000.0, 0)
    assert (np.diff(placed) >= 1).all()
    assert list(placed[:4]) == [1_000_000 - 3_000_000, 1_000_000 - 2_000_000, 1_000_000 - 1_000_000, 1_000_000]


def test_the_sentinel_rule_sample_by_sample():
    """The judge's sentinel on a hand-made channel, hold 4 samples at 1000/s: a run of 3 is sound, a run of 4 is dead
    from its first sample, and it stays dead until 4 in a row are out of the band, those 4 included."""
    x = np.array([0, -5, -5, -5, 0, -5, -5, -5, -5, 0, 0, -5, 0, 0, 0, 0, 0, 0], np.float32)
    dead = signalsref.sentinel_dead(x, 1000.0, 0.05, 4.0)
    assert list(dead.astype(int)) == [0, 0, 0, 0, 0, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 0]


def test_a_band_above_the_cards_nyquist_is_refused_by_name():
    settings = signalsref.SoundSettings(10.0, 5.0, 0.05, 20.0, (300.0, 2500.0), None)
    with pytest.raises(ValueError, match="sound.band1_high_hz"):
        signalsref.SoundRef(rp.SMALL_DAQ, settings, np.zeros((10, 4), np.float32), np.arange(10))
