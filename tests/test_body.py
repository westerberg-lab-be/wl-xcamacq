"""Heartbeats and breaths (`docs/contracts/beats-and-breaths.md`): the simulated clip and probe (`wl_xspectator.simbody`), and
the Python reference that finds each beat and each start of a breath in and out (`wl_xspectator.bodyref`), judged against the
simulation's true times. A sensor's file and the time code's test are read by C++ as well, which must say the same."""

from __future__ import annotations

import json
import math
import subprocess
import tempfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from pathlib import Path
from statistics import NormalDist

import numpy as np
import pytest

import signals_replay as rp
from wl_xspectator import bodyref, simbody, simsound
from wl_xspectator.bodyref import Kind, Settings, Why
from wl_xspectator.simbody import Event, Script
from wl_xspectator.simsound import DaqFacts

ROOT = Path(__file__).resolve().parent.parent
PULSE_FILE, BREATH_FILE = (ROOT / "sensors" / f"example-{name}.toml" for name in ("pulse", "breath"))
PULSE, BREATH = bodyref.load_sensor(PULSE_FILE), bodyref.load_sensor(BREATH_FILE)
#: The console's numbers, for these tests: the plan's rates, and ASSUMED ones.
HEART = Settings((Kind.BEAT,), slowest=90, fastest=300, rise_least=0.2, jump=1.0, quiet_ms=60, barcode_quiet_ms=950,
                 wait_ms=100, keep_s=30, after_break=4)
BREATHS = Settings((Kind.BREATH_IN, Kind.BREATH_OUT), slowest=15, fastest=90, rise_least=0.75, jump=0.5, quiet_ms=200,
                   barcode_quiet_ms=950, wait_ms=200, keep_s=30, after_break=2)
BARE = replace(PULSE, zeros_hz=(), poles_hz=(), pole_pairs_hz=(), gain=1.0)  # the undoing turned off: a file with no circuit
CARD = DaqFacts("small", 2000.0, (-10.0, 10.0), ("MIC", "MIC2", "ACC", "BARCODE_RAW", "BREATH", "GROUND", "PULSE"))


def _body(script=Script(), seconds=40.0, seed=1, pulse=PULSE, breath=BREATH, card=CARD) -> simbody.Body:
    return simbody.draw(script, pulse, breath, card, seconds, seed)


def _heart(body, facts=PULSE, settings=HEART, card=CARD) -> bodyref.BodyRef:
    return _judged("PULSE", body.volts, body.gaps, facts, settings, card)


def _breaths(body, facts=BREATH, settings=BREATHS, card=CARD) -> bodyref.BodyRef:
    return _judged("BREATH", body.volts, body.gaps, facts, settings, card)


# ---- C++ on the same samples ----------------------------------------------------------------------------------------

START_NS = 1_700_000_000_123_456_789  # sample 0's time on the program's clock: as large as one can be
NEAR_NS = 50_000  # C++ within 0.05 ms of Python: the plan's limit


class Foretold(bodyref.BodyRef):
    """The judge, which also keeps what it would answer to `at(0)` and `at(0.5)` after each event and each change of what is
    said, breaths out included: `asked`, by the millisecond. And `halves`, each event's kind and what its own finder says of
    half way on."""

    def __init__(self, *args):
        self.asked: dict[int, tuple] = {}
        self.halves: list[tuple] = []
        super().__init__(*args)

    def _counted(self, finder, now):
        before = len(self.events)
        super()._counted(finder, now)
        self._ask(now)
        if len(self.events) > before:
            self.halves.append((finder.kind, self._at(finder, 0.5, self.events[-1].found_s)))

    def _say(self, at, why):
        super()._say(at, why)
        self._ask(at)

    def _ask(self, now):
        found_s = ((now + 1) * self.group - 1) / self.rate
        self.asked[now] = tuple(self._at(self.finders[0], phase, found_s) if self.changes[-1][1] is Why.NONE else None
                                for phase in (0.0, 0.5))


def assert_foretells_the_same(said: dict, run: Foretold) -> None:
    """`at` in C++ after each block that told something, blocks of a millisecond at most, is what Python's was then."""
    assert len(said["asked"]) >= len({e.found_s for e in run.events})
    for frame, *got in said["asked"]:
        want = run.asked.get((frame + 1) // run.group - 1, (None, None))
        assert all(map(_same_moment, got, want)), (frame, got, want)


def _cpp(folder: Path, channel, volts, gaps, facts, settings, card=CARD, block_frames=40, lag_ns=0, at=(), **more) -> dict:
    """What C++'s `Body` says of the same samples (`xspectator_replay --body`), given in blocks of `block_frames`."""
    n = len(volts[channel])
    samples = simsound.interleave(card, {c: volts.get(c, np.zeros(n, np.float32)) for c in card.channels})
    simsound.write(folder / "card.xsdq", simsound.DaqData(card, block_frames, START_NS, lag_ns, samples))
    numbers = asdict(settings)
    del numbers["kinds"]
    (folder / "ask.json").write_text(json.dumps({
        "sensor": channel.lower(), "daq": str(folder / "card.xsdq"), "facts": asdict(facts), "settings": numbers,
        "gaps": gaps, "at": [(phase, START_NS + round(after_s * 1e9)) for phase, after_s in at], **more}))
    done = subprocess.run([rp.REPLAY, "--body", folder / "ask.json", "--out", folder / "said.json"], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return json.loads((folder / "said.json").read_text())


def _off_ns(ns, s) -> float:
    """How far a time of C++'s lies from one of Python's, ns. Both none is 0, one of them none is not."""
    if ns is None or s is None:
        return 0.0 if ns is s else math.inf
    return ns - START_NS - s * 1e9


def _same_moment(cpp, python) -> bool:
    if cpp is None or python is None:
        return cpp is python
    return abs(_off_ns(cpp[0], python.time_s)) < NEAR_NS and cpp[1] == pytest.approx(python.error_ms, rel=1e-4)


def assert_same(said: dict, run: bodyref.BodyRef) -> float:
    """C++ and Python give the same events, and say the same from the same sample on. The furthest apart any two times are, ns."""
    assert len(said["events"]) == len(run.events)
    furthest = 0.0
    for got, e in zip(said["events"], run.events):
        kind, number, time, found, error, next_, next_error, period, _, one_missed = got
        assert (kind, number, one_missed) == (e.kind, e.number, e.one_missed), e
        assert abs(_off_ns(found, e.found_s)) < 1000, e
        off = max(abs(_off_ns(time, e.time_s)), abs(_off_ns(next_, e.next_s)))
        assert off < NEAR_NS, (got, e)
        furthest = max(furthest, off)
        assert (error, period) == pytest.approx((e.error_ms, e.period_ms), rel=1e-4), (got, e)
        assert (next_error is None) == (e.next_error_ms is None) and (
            next_error is None or next_error == pytest.approx(e.next_error_ms, rel=1e-4)), (got, e)
    changes = [(Why.CARD, START_NS), *((Why(why), ns) for why, ns in said["changes"])]  # nothing has come yet: card
    if len(changes) > 1 and changes[1][1] == START_NS:
        del changes[0]
    assert [why for why, _ in changes] == [s.why for s in run.spans]
    assert all(abs(_off_ns(ns, s.start_s)) < 1000 for (_, ns), s in zip(changes, run.spans))
    return furthest


def _judged(channel, volts, gaps, facts, settings, card=CARD) -> bodyref.BodyRef:
    """What Python says of a session; and C++ must say the same, of every one that a test asks about."""
    run = Foretold(volts[channel], card.rate_hz, facts, settings, volts["BARCODE_RAW"], gaps)
    with tempfile.TemporaryDirectory() as folder:
        said = _cpp(Path(folder), channel, volts, gaps, facts, settings, card, block_frames=run.group)
    assert_same(said, run)
    assert_foretells_the_same(said, run)
    return run


def _times(run, kind=None) -> np.ndarray:
    return np.array([e.time_s for e in run.events if kind in (None, e.kind)])


def _off_ms(times, true) -> np.ndarray:
    """How far each time lies from the nearest true one, ms."""
    times, true = np.asarray(times, float), np.asarray(true, float)
    return 1000 * (times - true[np.abs(times[:, None] - true[None, :]).argmin(1)])


def _why(run, at_s: float) -> Why:
    return next(s.why for s in run.spans if s.start_s <= at_s < s.end_s)


def _whys(run, start_s: float, end_s: float) -> set[Why]:
    return {s.why for s in run.spans if s.start_s < end_s and s.end_s > start_s}


# ---- A sensor's file ------------------------------------------------------------------------------------------------


def _cpp_sensor(path) -> tuple[dict | None, str]:
    """What C++ reads in the file, or the key it refuses it by."""
    done = subprocess.run([rp.REPLAY, "--sensor", str(path)], capture_output=True, text=True)
    if done.returncode == 2:
        return None, done.stderr.split("\n")[0]
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout), ""


@pytest.mark.parametrize("path", [PULSE_FILE, BREATH_FILE])
def test_both_languages_read_the_same_sensor(path):
    said, _ = _cpp_sensor(path)
    assert said == json.loads(json.dumps(asdict(bodyref.load_sensor(path))))


KEYS = ("name", "gain", "zeros_hz", "poles_hz", "delay_ms", "delay_error_ms", "band_low_hz", "band_high_hz", "volts_low",
        "volts_high")


@pytest.mark.parametrize("key, value", [
    *((key, None) for key in KEYS), *((key, "-0.5") for key in KEYS), ("color", "3"), ("name", '""'), ("gain", "0"),
    ("gain", "nan"), ("gain", "true"), ("poles_hz", "[0]"), ("poles_hz", "3"), ("zeros_hz", "[1, -1]"), ("delay_error_ms", "inf"),
    ("band_high_hz", "1"), ("volts_high", "0.3"), ("pole_pairs_hz", "[[1.5, 2]]"), ("pole_pairs_hz", "[[-1.5, 0]]"),
    ("pole_pairs_hz", "[[-1.5]]"), ("pole_pairs_hz", "[-1.5, 2]"), ("pole_pairs_hz", "[[-1.5, inf]]"), ("delay_out_ms", "-1"),
    ("delay_out_ms", "nan"), ("delay_error_ms", "0"), ("delay_out_error_ms", "0.0"), ("delay_out_error_ms", "-1"), ("delay_out_error_ms", "true"),
])
def test_both_languages_refuse_a_wrong_sensor_by_the_same_key(tmp_path, key, value):
    lines = [line for line in PULSE_FILE.read_text().splitlines() if not line.startswith(f"{key} =")]
    (tmp_path / "s.toml").write_text("\n".join(lines + ([] if value is None else [f"{key} = {value}"])) + "\n")
    with pytest.raises(bodyref.SensorError) as refused:
        bodyref.load_sensor(tmp_path / "s.toml")
    assert refused.value.key == key and str(tmp_path) in str(refused.value)
    assert _cpp_sensor(tmp_path / "s.toml") == (None, key)


@pytest.mark.parametrize("more", ["", "delay_out_ms = 14.5\n", "delay_out_error_ms = 30\n"])
def test_a_breath_outs_own_delay_may_be_left_out(tmp_path, more):
    (tmp_path / "s.toml").write_text(BREATH_FILE.read_text() + more)
    facts = bodyref.load_sensor(tmp_path / "s.toml")
    assert (facts.delay_out_ms, facts.delay_out_error_ms) == (14.5 if "out_ms" in more else None, 30 if "error" in more else None)
    assert _cpp_sensor(tmp_path / "s.toml")[0] == json.loads(json.dumps(asdict(facts)))


def test_the_pairs_of_poles_may_be_left_out(tmp_path):
    text = "\n".join(line for line in PULSE_FILE.read_text().splitlines() if not line.startswith("pole_pairs_hz"))
    (tmp_path / "s.toml").write_text(text)
    assert bodyref.load_sensor(tmp_path / "s.toml").pole_pairs_hz == ()
    assert _cpp_sensor(tmp_path / "s.toml")[0]["pole_pairs_hz"] == []


# ---- The time code --------------------------------------------------------------------------------------------------


def test_the_simulated_code_is_the_boxs():
    """In second 5: a high of 10 ms, a low of 10, 32 bits of 5 that say 5, a low and a high of 10, then 800 of low."""
    line = simbody.time_code(np.arange(5000, 6000) / 1000 + 1e-6) > 2.5
    bits = [line[20 + 5 * b : 25 + 5 * b] for b in range(32)]
    assert all(b.all() or not b.any() for b in bits)
    assert int("".join("1" if b[0] else "0" for b in bits), 2) == 5
    assert line[:10].all() and not line[10:20].any() and not line[180:190].any() and line[190:200].all()
    assert not line[200:].any()


def test_both_languages_say_the_same_of_every_sample_of_the_code(tmp_path):
    rng = np.random.default_rng(3)
    line = _body(Script(events=(Event("box_off", 4.0, 7.5),)), 12.0).volts["BARCODE_RAW"].copy()
    line[17_000] = -9.0  # a spike
    line[19_000:19_400] = np.nan
    line[21_000:] = rng.normal(0, 0.3, len(line) - 21_000)  # noise alone, sometimes 1 V from end to end
    line.astype("<f4").tofile(tmp_path / "line")
    subprocess.run([rp.REPLAY, "--barcode", tmp_path / "line", "--rate", "2000", "--quiet-ms", "950", "--out",
                    tmp_path / "said"], check=True)
    said = np.fromfile(tmp_path / "said", np.uint8).astype(bool)
    judge = bodyref.BarcodeAlive(2000, 950)
    judged = np.concatenate([judge.block(line[:777]), judge.block(line[777:])])
    assert np.array_equal(said, judged)
    assert judged[2000:7000].all() and not judged[2 * 5600 : 2 * 7500].any()  # both answers were asked for


# ---- The simulation -------------------------------------------------------------------------------------------------


def test_the_circuit_shifts_the_basic_wave_as_the_research_note_says():
    """About 15 ms early at 120 beats a minute and 35 late at 180: the PulseSensor's schematic, computed there by itself."""
    t = np.arange(0, 40, 1 / simbody.FINE_HZ)
    bare = replace(PULSE, delay_ms=0.0)
    for rate, late_ms in ((120, -15.4), (180, 35.1)):
        w = 2 * np.pi * rate / 60
        out = simbody.through(bare, np.sin(w * t), simbody.FINE_HZ)
        middle = slice(10 * simbody.FINE_HZ, 30 * simbody.FINE_HZ)
        turned = np.angle(np.sum(out[middle] * np.exp(-1j * w * t[middle])) * 1j)
        assert -turned / w * 1000 == pytest.approx(late_ms, abs=0.5)
        assert 2 * abs(np.mean(out[middle] * np.exp(-1j * w * t[middle]))) == pytest.approx(
            abs(bodyref.response(bare, rate / 60)), rel=0.01)  # and the judge's own formula says the same size


def test_the_simulation_has_what_makes_it_hard():
    """The heart follows the breath, a wave has a notch, and the probe cools faster than it warms."""
    body = _body(seconds=200.0)
    lengths = np.diff(body.beats_s)
    since = body.beats_s[:-1] - body.breath_in_s[np.maximum(np.searchsorted(body.breath_in_s, body.beats_s[:-1]) - 1, 0)]
    fast = lengths[(since > 0.2) & (since < 0.6)].mean()
    slow = lengths[(since > 0.9) & (since < 1.3)].mean()
    assert 0.03 < slow / fast - 1 < 0.15
    t = np.arange(0, 3, 1 / simbody.FINE_HZ)
    wave = simbody._pulse_wave(t, np.arange(0.2, 6, 0.6), np.ones(10))
    one = wave[round(1.4 * simbody.FINE_HZ) : round(2.0 * simbody.FINE_HZ)]
    assert ((one[1:-1] > one[:-2]) & (one[1:-1] > one[2:])).sum() == 2  # a top, a notch, and a second top
    air = simbody._air(t, np.array([0.0, 1.5]), np.array([0.6, 2.1]), np.array([1.3, 2.8]), np.zeros(2))
    cooling = np.flatnonzero(air[3000:] < 1.0)[0] / simbody.FINE_HZ  # from 3 degrees to a third, from 1.5 s on
    warming = np.flatnonzero(air[1200:] > 2.0)[0] / simbody.FINE_HZ  # from 0 to two thirds, from 0.6 s on
    assert warming > 1.4 * cooling


def test_the_same_seed_draws_the_same_and_another_another():
    a, b, c = _body(seconds=5.0), _body(seconds=5.0), _body(seconds=5.0, seed=2)
    assert all(np.array_equal(a.volts[k], b.volts[k]) for k in a.volts) and np.array_equal(a.beats_s, b.beats_s)
    assert not np.array_equal(a.volts["PULSE"], c.volts["PULSE"])
    assert set(a.volts) == {"PULSE", "BREATH", "BARCODE_RAW", "GROUND"}


@pytest.mark.parametrize("wrong", [
    lambda: Event("sneeze", 0, 1), lambda: Event("lamp", 2, 1), lambda: Event("lamp", 0, 1, 0), lambda: Event("lamp", 0, math.inf),
    lambda: Script(heart=()), lambda: Script(heart=((0, 100), (0, 120))), lambda: Script(breath=((0, 0),)),
])
def test_a_script_that_cannot_be_is_refused(wrong):
    with pytest.raises(ValueError):
        wrong()


# ---- Undoing the circuit --------------------------------------------------------------------------------------------


def test_the_circuit_is_undone():
    """From 90 to 300 beats a minute the foot stays where it is. With the undoing off it moves with the rate: by about 11 ms
    between 120 and 180 beats a minute and 21 between 90 and 240. (The plan expected over 20 between 120 and 180. That is
    the basic wave, below, which moves by 50; a foot is made of the higher ones too, which the circuit moves less.)"""

    def mean_ms(rate, facts):
        body = _body(Script(heart=((0.0, rate),), plain=True), 30.0)
        off = _off_ms(_times(_heart(body, facts, replace(HEART, slowest=80, fastest=320))), body.beats_s)
        assert len(off) > 20
        return off.mean()

    undone = [mean_ms(rate, PULSE) for rate in (90, 120, 180, 240, 300)]
    assert max(undone) - min(undone) < 5
    bare = {rate: mean_ms(rate, BARE) for rate in (90, 120, 180, 240)}
    assert bare[180] - bare[120] > 8 and bare[240] - bare[90] > 16


def test_the_basic_wave_is_undone():
    """With the undoing off, the wave of the heart's own rate moves by more than 20 ms between 120 and 180 beats a minute; with
    it by less than 15 from 120 to 300, all of it the filter's own high-pass."""

    def late_ms(rate, facts):
        taps, ahead = bodyref.undo(facts, HEART.wait_ms)
        f = rate / 60
        turn = np.exp(-2j * np.pi * f * np.arange(-ahead, len(taps) - ahead) / 1000)
        through = bodyref.response(PULSE, f) * np.sum(taps * turn)
        return -np.angle(through) / (2 * np.pi * f) * 1000

    undone = [late_ms(rate, PULSE) for rate in (120, 180, 240, 300)]
    assert max(undone) - min(undone) < 15
    assert late_ms(180, BARE) - late_ms(120, BARE) > 20


@pytest.mark.parametrize("facts, wait", [(PULSE, 100), (BREATH, 200)])
def test_filter_and_circuit_give_the_target_within_5_percent(facts, wait):
    taps, ahead = bodyref.undo(facts, wait)
    assert ahead == wait
    f = np.linspace(facts.band_low_hz, facts.band_high_hz, 997)  # not the filter's own places
    turn = np.exp(-2j * np.pi * np.outer(f, np.arange(-ahead, len(taps) - ahead)) / bodyref.STEP_HZ)
    assert np.abs(turn @ taps * bodyref.response(facts, f) - bodyref.target(facts, f)).max() <= 0.0505


@pytest.mark.parametrize("facts, wait, key", [
    (replace(PULSE, band_low_hz=0.0), 100, "band_low_hz"),  # the clip's circuit passes nothing at 0 Hz
    (replace(PULSE, zeros_hz=(0.0, 0.0)), 100, "band_low_hz"),
    (PULSE, 20, "band_high_hz"),  # too short a look ahead for waves up to 15 Hz
    (replace(PULSE, band_high_hz=251.0), 100, "band_high_hz"),  # the filter would reach beyond half of 1000 a second
])
def test_a_sensor_that_cannot_be_undone_is_refused(facts, wait, key):
    with pytest.raises(bodyref.SensorError) as refused:
        bodyref.undo(facts, wait)
    assert refused.value.key == key


def test_the_sensors_delay_is_taken_off():
    slow_clip = replace(PULSE, delay_ms=80.0)
    body = _body(Script(plain=True), 20.0, pulse=slow_clip)
    assert np.abs(_off_ms(_times(_heart(body, slow_clip)), body.beats_s)).max() < 5


# ---- The plan's Review Focus, and each reason of "not measured" -----------------------------------------------------


def test_the_box_off_is_not_measured_by_the_missing_code_within_a_second():
    """0 V on every channel. The clip's lowest voltage is 0.3 V, so its own end stop speaks first; with stops that leave 0 V
    inside, only the code can tell."""
    body = _body(Script(events=(Event("box_off", 20.0, 26.0),)))
    wide = {"volts_low": -4.0, "volts_high": 9.0}
    for run in (_heart(body, replace(PULSE, **wide)), _breaths(body, replace(BREATH, **wide))):
        assert _why(run, 19.9) is Why.NONE
        assert _whys(run, 21.0, 26.0) == {Why.NO_BARCODE}
        assert not any(20.0 <= e.time_s < 26.0 for e in run.events)
        assert _why(run, 26.0 + 1.1) is Why.STARTING
    assert _why(_heart(body), 20.01) is Why.CLIPPED


@pytest.mark.parametrize("seed", range(5))
def test_a_clip_on_the_chair_gives_no_beats(seed):
    """Drift and hum, no pulse. The first second may still hold the fall itself."""
    body = _body(Script(events=(Event("clip_off", 20.0, 60.0),)), 80.0, seed)
    run = _heart(body)
    assert not any(20.3 < e.time_s < 59.7 for e in run.events)
    assert _whys(run, 24.0, 60.0) == {Why.FLAT}
    after = _times(run)[_times(run) > 60.0]
    assert after[0] < 66.0 and np.abs(_off_ms(after, body.beats_s)).max() < 25


@pytest.mark.parametrize("seed", range(5))
def test_a_heart_that_jumps_is_followed_and_its_prediction_says_so(seed):
    """From 120 to 200 within three beats: no beat lost, and the prediction's error grows, then falls again."""
    body = _body(Script(heart=((0.0, 120.0), (30.0, 120.0), (31.2, 200.0))), 60.0, seed)
    run = _heart(body)
    true = body.beats_s[(body.beats_s > 25) & (body.beats_s < 45)]
    assert np.abs(_off_ms(true, _times(run))).max() < 25
    error = {at: np.mean([e.next_error_ms for e in run.events if at <= e.time_s < at + 2]) for at in (27, 31.5, 50)}
    assert error[31.5] > 3 * error[27] and error[50] < error[31.5] / 2


@pytest.mark.parametrize("seed", range(6))
def test_a_drop_of_juice_is_no_breath(seed):
    """At six places of the breath: not measured from the drop until breaths are plain, and every breath sent is a true one."""
    body = _body(Script(events=(Event("juice", 40.0 + 0.25 * seed, 45.0 + 0.25 * seed),)), 80.0, seed)
    run = _breaths(body)
    drop = 40.0 + 0.25 * seed
    assert _why(run, drop) is Why.NONE
    assert Why.NONE not in _whys(_breaths(body, settings=replace(BREATHS, keep_s=0)), drop + 1.0, drop + 8.0)
    assert Why.NONE not in _whys(run, drop + 0.5, drop + 1.0)
    assert Why.UNSTEADY in _whys(run, drop, drop + 1.0)
    assert not any(drop - 0.05 < e.time_s < drop + 20.0 and abs(_off_ms([e.time_s], body.breaths_s)[0]) > 100
                   for e in run.events)
    assert _why(run, 79.0) is Why.NONE


def test_lost_blocks_lose_their_beats_and_later_ones_keep_their_times():
    script = Script(events=(Event("lost", 20.1, 20.35),))
    body = _body(script)
    whole = _heart(_body())
    run = _heart(body)
    assert body.gaps == ((40_200, 40_700),)
    assert _why(run, 20.2) is Why.CARD and _why(run, 20.36) is Why.STARTING
    assert not any(20.1 - HEART.wait_ms / 1000 < e.time_s < 20.35 + run.back / 1000 for e in run.events)  # nothing across the hole
    late = _times(run)[_times(run) > 30]
    assert len(late) and np.abs(_off_ms(late, _times(whole))).max() < 0.01
    # The volts of the lost blocks are not used, whatever they hold
    filled = replace_gap(body, 3.0)
    assert _heart(filled).events == run.events


def replace_gap(body, volts):
    out = simbody.Body({k: v.copy() for k, v in body.volts.items()}, body.beats_s, body.breath_in_s, body.breath_out_s, body.gaps)
    for a, b in body.gaps:
        for v in out.volts.values():
            v[a:b] = volts
    return out


@pytest.mark.parametrize("event, why", [("lost", Why.CARD), ("sentinel", Why.SENTINEL), ("box_off", Why.CLIPPED)])
def test_what_the_input_itself_says_is_said_at_once(event, why):
    body = _body(Script(events=(Event(event, 20.0, 23.0),)))
    run = _heart(body)
    assert _why(run, 19.99) is Why.NONE and _why(run, 20.002) is why
    assert _why(run, 23.0 + 0.9) is Why.STARTING  # the code runs again within this; then eight beats
    assert not any(20.0 <= e.time_s < 23.0 for e in run.events)


def test_the_sentinel_goes_before_the_code_and_the_code_before_the_end_stop():
    body = _body(Script(events=(Event("sentinel", 10.0, 20.0), Event("box_off", 12.0, 20.0))))
    assert _why(_heart(body), 11.0) is Why.SENTINEL
    assert _why(_heart(body), 14.0) is Why.NO_BARCODE  # 0 V, below the clip's lowest too


def test_a_voltage_at_the_sensors_end_is_clipped():
    """A light so strong that the output stands at its top."""
    body = _body(Script(events=(Event("lamp", 20.0, 22.0, 20.0),)))
    assert Why.CLIPPED in _whys(_heart(body), 20.0, 20.3)


def test_a_heart_outside_the_allowed_rates_is_unsteady():
    """At 190 beats a minute, with at most 150 allowed."""
    body = _body(Script(heart=((0.0, 120.0), (20.0, 120.0), (21.0, 190.0)), plain=True), 30.0)
    run = _heart(body, settings=replace(HEART, slowest=60, fastest=150))
    assert _why(run, 20.0) is Why.NONE
    assert Why.UNSTEADY in _whys(run, 21.0, 25.0) and Why.NONE not in _whys(run, 25.0, 30.0)


def test_eight_beats_come_before_the_first_is_sent():
    body = _body()
    run = _heart(body)
    assert [s.why for s in run.spans][-2:] == [Why.STARTING, Why.NONE]
    before = int((body.beats_s < run.events[0].time_s - 0.05).sum())
    assert 7 <= before <= 10  # the filter and the start take the first beat or two


# ---- What was usual before a short break -------------------------------------------------------------------------------


@pytest.mark.parametrize("event", [("lost", 20.0, 20.3), ("sentinel", 20.0, 23.0), ("lamp", 20.0, 21.0, 20.0), ("clip_off", 20.0, 30.0)])
def test_after_a_short_break_the_beat_asked_for_is_the_first_sent(event):
    """After a gap, a clipped, a dead and a flat stretch: all before it go unsent, and one more when the first is cut."""
    body = _body(Script(heart=((0.0, 120.0),), events=(Event(*event),), plain=True), 45.0)
    for keep_s, after_break, least, most in ((30.0, 2, 1, 2), (30.0, 4, 3, 4), (30.0, 8, 7, 10), (0.0, 2, 7, 10)):
        run = _heart(body, settings=replace(HEART, keep_s=keep_s, after_break=after_break))
        again = [s for s in run.spans if s.start_s >= event[1]]
        assert {s.why for s in again} & {Why.CARD, Why.SENTINEL, Why.CLIPPED, Why.FLAT}
        from_s = event[2] + (0.0 if event[0] == "clip_off" else run.back / 1000)
        first = next(e for e in run.events if e.found_s > event[2])
        assert least <= ((body.beats_s > from_s) & (body.beats_s < first.time_s - 0.05)).sum() <= most, (keep_s, after_break)
        assert len(_pairs(body.beats_s, _times(run), REACH_S[Kind.BEAT])) == len(run.events)  # none false


def _beats_like(*parts) -> dict:
    """Beats without any noise: each part `(from_s, to_s, height)` one every 0.5 s, no signal between parts; and a running code."""
    t = np.arange(0, 40, 1 / 2000)
    wave = np.zeros(len(t))
    for start, end, height in parts:
        for at in np.arange(start, end, 0.5):
            wave += height * np.exp(-((t - at - 0.25) ** 2) / (2 * 0.04**2))
    return {"PULSE": (2 + wave).astype(np.float32), "BARCODE_RAW": simbody.time_code(t)}


@pytest.mark.parametrize("after, same", [
    ([(22, 40, 1.0)], False), ([(22, 40, 0.7)], False),
    ([(22, 40, 0.45)], True),  # lower than half of what was usual
    ([(22, 40, 3.0)], True),  # higher than the usual jump allows
    ([(22, 22.5, 1.0), (22.15, 22.65, 1.0), (23, 40, 1.0)], True),  # the second one too early
    ([(22, 22.5, 1.0), (23.3, 40, 1.0)], True),  # and too late
])
def test_what_is_not_in_line_waits_for_eight_as_after_a_long_break(after, same):
    volts = _beats_like((0, 18, 1.0), *after)
    facts = replace(BARE, volts_high=9.0)
    kept, eight = (_judged("PULSE", volts, (), facts, replace(HEART, keep_s=k)) for k in (30, 0))
    assert kept.events[0] == eight.events[0] and eight.events[-1].time_s > 39
    assert (kept.events == eight.events) is same
    assert ([s for s in kept.spans if s.why is Why.NONE] == [s for s in eight.spans if s.why is Why.NONE]) is same
    if not same:
        first = next(e for e in kept.events if e.time_s > 20)
        assert first.time_s == pytest.approx(next(e.time_s for e in eight.events if e.time_s > 20) - 2.0, abs=0.01)  # four beats sooner
        assert first.period_ms == pytest.approx(500, abs=0.1)


def test_from_the_eighth_on_nothing_is_kept():
    body = _body(HARD, 60.0)
    assert _heart(body, settings=replace(HEART, after_break=8)).events == _heart(body, settings=replace(HEART, keep_s=0)).events


def test_a_beat_after_a_short_break_foretells_the_next_by_what_was_missed_before():
    """The first sent has its `next` and `at(0.5)`, with the error of before the break, and none that reaches across it."""
    volts = _beats_like((0, 15.2, 1.0), (17.2, 40, 1.0))  # the beats after it come 0.2 s later in the half second than before
    kept, eight = (_judged("PULSE", volts, (), BARE, replace(HEART, keep_s=k)) for k in (30, 0))
    first = next(e for e in kept.events if e.time_s > 17)
    assert first.next_s == pytest.approx(first.time_s + 0.5, abs=0.001) and first.next_error_ms < 5.5
    assert next(e for e in eight.events if e.time_s > 17).next_s is None
    assert all(e.next_error_ms < 5.5 for e in kept.events if e.next_s is not None)


def test_after_a_longer_break_eight_are_waited_for():
    """The first new one in line must be found within `keep_s` of the moment that ended the measuring."""
    volts = _beats_like((0, 18, 1.0), (28, 40, 1.0))
    eight = _judged("PULSE", volts, (), BARE, replace(HEART, keep_s=0))
    ended = next(s.end_s for s in eight.spans if s.why is Why.NONE)
    found = next(s.start_s for s in _judged("PULSE", volts, (), BARE, HEART).spans if s.why is Why.STARTING and s.start_s > 20)
    for more_s, same in ((-0.002, True), (0.002, False)):
        kept = _judged("PULSE", volts, (), BARE, replace(HEART, keep_s=found - ended + more_s))
        assert (kept.events == eight.events) is same


def test_a_long_stretch_of_bad_signal_counts_from_its_first_moment():
    """`keep_s` runs from the end of the measuring, not from each bad millisecond after it."""
    volts = _beats_like((0, 40, 1.0))
    volts["PULSE"][round(18 * 2000) : round(22 * 2000)] = -5.0
    eight, short, long = (_judged("PULSE", volts, (), BARE, replace(HEART, keep_s=k)).events for k in (0, 3, 6))
    assert short == eight and long != eight


@pytest.mark.parametrize("gap_s", [0.2, 0.6, 1.0, 1.4])
def test_breathing_that_shifts_over_a_break_is_foretold_from_the_new_breaths(gap_s):
    """Also when a breath out is the first told after it: what C++ foretells then does not hang on a breath in of before."""
    t = np.arange(0, 60, 1 / 2000)
    turn = 2 * np.pi * np.where(t < 40, t, t + 0.7) / 1.5
    volts = {"BREATH": (2 + 1.5 * np.tanh(2 * np.sin(turn))).astype(np.float32), "BARCODE_RAW": simbody.time_code(t)}
    volts["BREATH"][round(39.9 * 2000) : round((40 + gap_s) * 2000)] = -5.0
    run = _judged("BREATH", volts, (), replace(BREATH, gain=1.0, zeros_hz=(), poles_hz=()), BREATHS)
    first = next(e for e in run.events if e.time_s > 40)
    feet = _times(run, Kind.BREATH_IN)
    said = run.asked[round((first.found_s * 2000 + 1) / 2) - 1][0]
    assert abs((said.time_s - feet[-1] + 0.75) % 1.5 - 0.75) < 0.01


def test_after_a_short_break_the_second_of_each_kind_of_breath_is_sent():
    t = np.arange(0, 60, 1 / 2000)
    volts = {"BREATH": (2 + 1.5 * np.tanh(2 * np.sin(2 * np.pi * t / 1.5))).astype(np.float32), "BARCODE_RAW": simbody.time_code(t)}
    volts["BREATH"][round(39.9 * 2000) : round(40.1 * 2000)] = -5.0
    facts = replace(BREATH, gain=1.0, zeros_hz=(), poles_hz=())
    run, eight = (_judged("BREATH", volts, (), facts, replace(BREATHS, keep_s=k)) for k in (30, 0))
    all_of = {kind: _times(run, kind)[5] + 1.5 * np.arange(60) for kind in BREATHS.kinds}
    ready_s = 40.1 + run.back / 1000
    for kind, times in all_of.items():
        first = next(e for e in run.events if e.kind is kind and e.time_s > 40)
        assert ((times > ready_s) & (times < first.time_s - 0.05)).sum() == 1, kind
        assert first.time_s < next(e.time_s for e in eight.events if e.time_s > 40) - 6


def test_a_breath_is_sent_only_when_the_other_kind_was_in_line_too():
    """The usual breath out is higher (3) than the usual breath in is deep (2.5). After the break the probe warms by 1.35 between
    the first two breaths in: enough to part them, too little for a breath out. Nothing is said yet, for one may have been missed."""
    stairs = [3.0, 0.5, 3.5, 1.0, 4.0, 1.5, 4.5, 0.0]
    levels = [0.0, *stairs * 5, 3.0, 0.5, 3.5]  # up and down by turns, 0.75 s each; the break lies on the last of them
    broken_s = 0.75 * len(levels) - 0.4
    levels += [0.8, 2.15, 0.8, 3.5, 0.8, 3.5, 0.8, 3.5]
    t = np.arange(0, 0.75 * len(levels), 1 / 2000)
    n, into = (t / 0.75).astype(int), np.clip((t % 0.75) / 0.3, 0, 1)
    before, now = np.array([0.0, *levels])[n], np.array(levels)[n]
    volts = {"BREATH": (2 + before + (now - before) * (1 - np.cos(np.pi * into)) / 2).astype(np.float32), "BARCODE_RAW": simbody.time_code(t)}
    volts["BREATH"][(t > broken_s) & (t < broken_s + 0.02)] = -5.0
    run = _judged("BREATH", volts, (), replace(BREATH, gain=1.0, zeros_hz=(), poles_hz=(), volts_high=9.0), BREATHS)
    assert _why(run, broken_s - 0.1) is Why.NONE and _why(run, broken_s + 0.01) is Why.SENTINEL
    first_in = 0.75 * (len(levels) - 8)  # breaths in set in at this, 1.5 s, 3 s after it; the first breath out 2.25 s after it
    after = [(e.kind, round((e.time_s - first_in) / 0.75)) for e in run.events if e.time_s > broken_s]
    assert after[:3] == [(Kind.BREATH_IN, 4), (Kind.BREATH_OUT, 5), (Kind.BREATH_IN, 6)]


@pytest.mark.parametrize("times", [0.5, 2.0])
def test_a_clip_that_comes_back_at_another_height_sends_nothing_false(times):
    """Off the ear for ten seconds, and then on it with waves of half or twice the height."""
    facts = replace(PULSE, volts_low=-9.0, volts_high=9.0)
    for seed in range(8):
        body = _body(Script(events=(Event("clip_off", 20.0, 30.0),)), 60.0, seed, pulse=facts)
        volts = body.volts | {"PULSE": body.volts["PULSE"].copy()}
        volts["PULSE"][60_000:] = 2.5 + times * (volts["PULSE"][60_000:] - 2.5)
        sent = _times(_judged("PULSE", volts, (), facts, HEART))
        sent = sent[sent > 30]
        assert len(sent) > 30 and len(_pairs(body.beats_s, sent, REACH_S[Kind.BEAT])) == len(sent)


def test_a_leap_that_is_no_slope_is_no_rise():
    """Up again right after a lowest value, each slope over two samples falling: there is no steepest place to take a foot at."""
    finder = bodyref._Rises(Kind.BEAT, HEART, 0, 0.0, 0.4)
    assert [finder.step([10.0, 5.0, 0.0, 3.0], n) for n in range(4)] == [None] * 4


# ---- Breaths ----------------------------------------------------------------------------------------------------------


def test_breaths_in_and_out_take_turns():
    run = _breaths(_body(seconds=60.0))
    kinds = [e.kind for e in run.events]
    assert len(kinds) > 50 and all(a is not b for a, b in zip(kinds, kinds[1:]))
    assert not any(e.one_missed for e in run.events)


def test_the_second_of_two_breaths_in_a_row_is_marked():
    """A sniff: out, in, and out again too soon after the first to count. The breath in after it follows a breath in."""
    t = np.arange(0, 40, 1 / simbody.FINE_HZ)
    plain = [(1.5 * i, 1.5 * i + 0.75) for i in range(20)]  # when each breath goes in, and out
    sniff = [(30.0, 30.75), (31.0, 31.3), (31.75, 32.5)]
    turns = plain + sniff + [(33.25 + 1.5 * i, 34.0 + 1.5 * i) for i in range(4)]
    warm = np.zeros(len(t))
    for (_, out), (in_, _) in zip(turns, turns[1:]):
        warm[(t >= out) & (t < in_)] = 3.0
    volts = 2.0 + simbody.through(BREATH, warm, simbody.FINE_HZ)
    events = _judged("BREATH", {"BREATH": volts, "BARCODE_RAW": simbody.time_code(t)}, (), BREATH, BREATHS).events
    marked = [e for e in events if e.one_missed]
    assert [e.kind for e in marked] == [Kind.BREATH_IN]
    assert marked[0].time_s == pytest.approx(31.75, abs=0.05)


def test_a_breath_out_takes_its_own_delay_and_error():
    body = _body(seconds=60.0)
    same = _breaths(body)
    own = _breaths(body, replace(BREATH, delay_out_ms=BREATH.delay_ms + 13, delay_out_error_ms=40.0))
    for kind, later_ms, least_ms in ((Kind.BREATH_IN, 0, 25), (Kind.BREATH_OUT, 13, 40)):
        assert np.allclose(_times(same, kind) - _times(own, kind), later_ms / 1000, rtol=0, atol=1e-9)
        assert all(least_ms <= e.error_ms < least_ms + 5 for e in own.events if e.kind is kind)
        told = [(a, b) for a, b in zip(same.events, own.events) if a.kind is kind and b.next_s is not None]
        assert told and all(b.next_error_ms >= least_ms for _, b in told)


def test_each_kind_has_its_own_error():
    """The probe warms more slowly than it cools, so noise moves the start of a breath out further."""
    run = _breaths(_body(seconds=100.0), replace(BREATH, delay_error_ms=0.0))
    error = {k: np.median([e.error_ms for e in run.events if e.kind is k]) for k in BREATHS.kinds}
    assert error[Kind.BREATH_OUT] > error[Kind.BREATH_IN] > 0


# ---- Predicting -------------------------------------------------------------------------------------------------------


def test_any_point_of_a_beat_to_come_is_predicted():
    """A steady heart: `at` gives the first such moment after the time asked for, however far on within its reach: the longest
    interval, 0.667 s, after the last sample."""
    body = _body(Script(heart=((0.0, 150.0),), plain=True), 30.0)
    run = _heart(body)
    for after in (30.0, 30.33, 30.5, 30.665):
        for phase in (0.0, 0.25, 0.8):
            said = run.at(phase, after)
            assert after < said.time_s <= after + 0.401
            true = body.beats_s[-1] + 0.4 * phase
            assert (said.time_s - true + 0.2) % 0.4 - 0.2 == pytest.approx(0, abs=0.004)
            assert said.error_ms == pytest.approx(PULSE.delay_error_ms, abs=1.0)
    with pytest.raises(ValueError):
        run.at(1.0, 30.0)


def test_an_input_that_stopped_predicts_nothing(tmp_path):
    """After the last sample `at` still answers for the longest interval, the time after which silence would be flat; then no
    more. In both languages."""
    body = _body(Script(heart=((0.0, 150.0),), plain=True), 30.0)
    run, last_s = _heart(body), 30.0 - 0.0005
    asked = [(phase, last_s + 0.667 + more) for phase in (0.0, 0.5) for more in (-0.1, -0.00001, 0.00001, 0.1, 30.0)]
    answers = [run.at(*ask) for ask in asked]
    assert [a is not None for a in answers] == [True, True, False, False, False] * 2
    said = _cpp(tmp_path, "PULSE", body.volts, (), PULSE, HEART, at=asked)["at"]
    assert all(map(_same_moment, said, answers))


def test_nothing_is_predicted_more_than_24_beats_on():
    """With a slowest rate of 1 a minute, silence would be flat only after a minute: then this ends it."""
    run = _heart(_body(Script(heart=((0.0, 150.0),), plain=True), 90.0), settings=replace(HEART, slowest=1.0))
    foot = run.events[-1].time_s
    assert run.at(0.0, foot + 23.5 * 0.4) is not None and run.at(0.0, foot + 24.5 * 0.4) is None


def test_a_beat_is_told_in_time_to_foretell_the_next():
    """At 120 beats a minute half are told within 250 ms of their foot and 95 % within 350, and the next foot still to come is
    the next or the one after."""
    late, ahead = [], []
    for seed in range(5):
        for e in _heart(_body(Script(heart=((0.0, 120.0),)), 60.0, seed)).events:
            late.append(e.found_s - e.time_s)
            if e.next_s is not None:
                ahead.append(round((e.next_s - e.time_s) / (e.period_ms / 1000)))
    assert len(late) > 400
    assert np.median(late) <= 0.250 and np.percentile(late, 95) <= 0.350
    assert set(ahead) <= {1, 2}


def test_no_prediction_before_ten_were_judged_nor_while_not_measured():
    run = _heart(_body())
    without = [e for e in run.events if e.next_s is None]
    assert without and run.events[: len(without)] == without  # at the start only
    first = run.events[len(without)]
    ahead = round((first.next_s - first.time_s) / (first.period_ms / 1000))
    assert 7 + first.number + 1 >= 10 + ahead  # each of the ten had a foot to start from and one to be judged by
    lost = _heart(_body(Script(events=(Event("lost", 39.0, 39.5),))))
    assert lost.at(0.0, 40.0) is None


def test_the_next_event_told_is_still_to_come():
    for run in (_heart(_body()), _breaths(_body(seconds=60.0))):
        told = [e for e in run.events if e.next_s is not None]
        assert told and all(e.found_s < e.next_s <= e.found_s + e.period_ms / 1000 + 1e-9 for e in told)


# ---- In order, live ---------------------------------------------------------------------------------------------------


def test_what_is_found_by_a_moment_does_not_hang_on_what_comes_later():
    """A recording cut anywhere gives the same events up to there: nothing looks ahead of what `found_s` says."""
    script = Script(events=(Event("movement", 12.0, 14.0), Event("lost", 25.0, 25.2)))
    body = _body(script, 45.0)
    for channel, facts, settings in (("PULSE", PULSE, HEART), ("BREATH", BREATH, BREATHS)):
        whole = bodyref.find(body.volts[channel], 2000.0, facts, settings, body.volts["BARCODE_RAW"], body.gaps)
        assert whole
        for end in (47_000, 60_001, 88_888):
            cut = bodyref.find(body.volts[channel][:end], 2000.0, facts, settings, body.volts["BARCODE_RAW"][:end], body.gaps)
            got = [e for e in whole if e.found_s <= ((end // 2) * 2 - 1) / 2000]
            assert [(e.kind, e.number, e.found_s) for e in cut] == [(e.kind, e.number, e.found_s) for e in got]
            assert np.allclose([e.time_s for e in cut], [e.time_s for e in got], atol=1e-9)


def test_a_faster_card_gives_the_same_beats():
    """The card's samples are averaged down to 1000 a second, and an average's time is the middle of its samples'."""
    fast, slow = replace(CARD, rate_hz=10_000.0), replace(CARD, rate_hz=1000.0)
    script = Script(plain=True)
    slow_run = _heart(_body(script, 20.0, card=slow), card=slow)
    fast_run = _heart(_body(script, 20.0, card=fast), card=fast)
    assert len(slow_run.events) == len(fast_run.events) > 20
    assert np.allclose(_times(slow_run), _times(fast_run), rtol=0, atol=1e-4)  # the middles lie 0.45 ms apart
    body = _body(script, 5.0)
    with pytest.raises(ValueError, match="rate_hz"):
        bodyref.find(body.volts["PULSE"], 2500.0, PULSE, HEART, body.volts["BARCODE_RAW"])


def test_the_spans_cover_the_session_without_a_hole():
    body = _body(Script(events=(Event("sentinel", 5.0, 6.0), Event("clip_off", 20.0, 25.0))))
    said = bodyref.spans(body.volts["PULSE"], 2000.0, PULSE, HEART, body.volts["BARCODE_RAW"])
    assert said[0].start_s == 0 and said[-1].end_s == 40.0
    assert all(a.end_s == b.start_s and a.why is not b.why and a.start_s < a.end_s for a, b in zip(said, said[1:]))


@pytest.mark.parametrize("change", [{"slowest": 0}, {"fastest": 80}, {"rise_least": math.nan}, {"jump": -1}, {"quiet_ms": 0},
                                    {"slowest": 0.5}, {"fastest": 1001}, {"quiet_ms": 201}, {"wait_ms": 2001}, {"barcode_quiet_ms": 2001},
                                    {"keep_s": -1}, {"keep_s": math.inf}, {"after_break": 1}, {"after_break": 9},
                                    {"after_break": 4.0}, {"after_break": True},
                                    {"kinds": (Kind.BREATH_IN,)}])
def test_settings_that_cannot_be_are_refused_by_name(change):
    with pytest.raises(ValueError, match=next(iter(change))):
        replace(HEART, **change)


# ---- C++ against Python ------------------------------------------------------------------------------------------------
# Every session above was given to C++ too, by `_judged`, and so is every standard session below.

HARD = Script(events=(Event("movement", 10.0, 12.0), Event("lost", 14.0005, 14.02), Event("sentinel", 22.0, 22.3),
                      Event("lost", 30.0, 30.0005), Event("clip_off", 36.0, 40.0), Event("juice", 45.0, 48.0)))


@pytest.mark.parametrize("channel, facts, settings", [("PULSE", PULSE, HEART), ("BREATH", BREATH, BREATHS)])
def test_blocks_of_any_size_give_the_same(tmp_path, channel, facts, settings):
    """Gaps inside a millisecond, and reasons that come and go within one block, among them."""
    body = _body(HARD, 110.0)
    run = Foretold(body.volts[channel], CARD.rate_hz, facts, settings, body.volts["BARCODE_RAW"], body.gaps)
    assert len(run.events) > 20 and len(run.spans) > 6
    asked = [(phase, 110.0 + later) for phase in (0.0, 0.3, 0.99) for later in (-0.5, 0.0, 0.7, 3.0, 90.0)]
    said = {n: _cpp(tmp_path, channel, body.volts, body.gaps, facts, settings, block_frames=n, at=asked)
            for n in (1, 7, 500, 5000)}
    for n, one in said.items():
        assert_same(one, run)
        assert (one["events"], one["changes"]) == (said[1]["events"], said[1]["changes"]), n
        assert all(_same_moment(got, run.at(*ask)) for got, ask in zip(one["at"], asked)), n
    assert any(half is not None for _, _, half in said[1]["asked"])
    assert_foretells_the_same(said[1], run)


@pytest.mark.parametrize("delay_ms, off_ns", [(3.0, 0), (None, 3_000_000)])
def test_the_cards_delay_is_taken_off_or_the_times_are_said_to_be_arrivals(tmp_path, delay_ms, off_ns):
    body, card = _body(), replace(CARD, delay_ms=delay_ms)
    run = _heart(body)
    said = _cpp(tmp_path, "PULSE", body.volts, body.gaps, PULSE, HEART, card, lag_ns=3_000_000)
    assert len(said["events"]) == len(run.events) > 20
    for got, e in zip(said["events"], run.events):
        assert _off_ns(got[2], e.time_s) == pytest.approx(off_ns, abs=1000)
        assert got[8] is (delay_ms is None)


def arrivals(late_ms, block_frames: int, card=CARD) -> list[int]:
    """How much later than evenly each block arrives, ns, when block k is held up by `late_ms[k]`: never before the one ahead of it."""
    block_ns = block_frames / card.rate_hz * 1e9
    even = np.arange(len(late_ms)) * block_ns
    return np.round(np.maximum.accumulate(even + np.asarray(late_ms) * 1e6) - even).astype(np.int64).tolist()


BOTH = pytest.mark.parametrize("channel, facts, settings", [("PULSE", PULSE, HEART), ("BREATH", BREATH, BREATHS)])


def moved_ms(even: dict, other: dict) -> np.ndarray:
    """How much later the same events are told to have been, ms. All else that is said of them is the same."""
    a, b = ([(e[0], e[1], e[4], e[6], e[7], e[9]) for e in said["events"]] for said in (even, other))
    assert a == b and len(a) > 20  # number, stated errors, period
    return np.array([(y[2] - x[2]) / 1e6 for x, y in zip(even["events"], other["events"])])


@BOTH
def test_a_late_block_moves_nothing(tmp_path, channel, facts, settings):
    """One block 50 ms late, and those behind it with it, about every 3 s from the first second on: no event moves by over 1 ms,
    the plan's limit. (Placed by each block's own arrival, up to 50.)"""
    body = _body(seconds=120.0)
    late = np.zeros(12_000)
    late[100::307] = 50.0
    even = _cpp(tmp_path, channel, body.volts, (), facts, settings, block_frames=20)
    held = _cpp(tmp_path, channel, body.volts, (), facts, settings, block_frames=20, late_ns=arrivals(late, 20))
    assert np.abs(moved_ms(even, held)).max() <= 1.0
    late = np.random.default_rng(4).uniform(0, 5, 12_000)
    uneven = _cpp(tmp_path, channel, body.volts, (), facts, settings, block_frames=20, late_ns=arrivals(late, 20))
    assert np.abs(moved_ms(even, uneven)).max() <= 1.0


@BOTH
@pytest.mark.parametrize("ppm", [-100, 100])
def test_a_card_whose_clock_runs_apart_is_followed(tmp_path, channel, facts, settings, ppm):
    """Ten minutes, blocks 0 to 5 ms late: no event further off by more than 2 ms, the plan's limit."""
    body = _body(seconds=SECONDS)
    apart = np.arange(1, 60_001) * 10.0 * ppm / 1e6  # ms
    even = _cpp(tmp_path, channel, body.volts, (), facts, settings, block_frames=20)
    said = _cpp(tmp_path, channel, body.volts, (), facts, settings, block_frames=20,
                late_ns=arrivals(apart + np.random.default_rng(4).uniform(0, 5, 60_000), 20))
    should = np.array([(e[2] - START_NS) / 1e6 * ppm / 1e6 for e in even["events"]])
    assert np.abs(should).max() > 50
    assert np.abs(moved_ms(even, said) - should).max() <= 2.0


def test_the_first_second_tells_nothing_in_either_language():
    """With rates so fast that eight beats come sooner, `starting` lasts until the card's clock is believed."""
    t = np.arange(0, 3, 1 / 2000)
    volts = {"PULSE": (2 + np.exp(-((t % 0.068 - 0.034) ** 2) / (2 * 0.006**2))).astype(np.float32), "BARCODE_RAW": simbody.time_code(t)}
    facts = replace(BARE, band_low_hz=0.0, band_high_hz=60.0)
    run = _judged("PULSE", volts, (), facts, replace(HEART, slowest=800, fastest=1000, quiet_ms=10, wait_ms=40))
    assert 1.0 <= run.events[0].found_s < 1.07 and run.events[0].number == 0
    assert _why(run, 0.99) is Why.STARTING


@pytest.mark.parametrize("facts, wait", [(PULSE, 100), (BREATH, 200)])
def test_both_languages_make_the_same_filter(tmp_path, facts, wait):
    body = _body(seconds=0.1)
    settings = replace(HEART, wait_ms=wait)
    said = np.array(_cpp(tmp_path, "PULSE", body.volts, (), facts, settings)["taps"])
    taps, _ = bodyref.undo(facts, wait)
    assert len(said) == len(taps)
    assert np.abs(said - taps).sum() < 1e-5 * np.abs(taps).sum()


# ---- The standard session ---------------------------------------------------------------------------------------------

SECONDS, SEEDS = 600.0, 20
FOUND, FALSE, NEAR = 0.95, 0.02, 0.95  # the plan's limits, set before any result
WITHIN_MS = {Kind.BEAT: 25, Kind.BREATH_IN: 100, Kind.BREATH_OUT: 100}
COVERED = (0.90, 0.99)
REACH_S = {Kind.BEAT: 0.10, Kind.BREATH_IN: 0.30, Kind.BREATH_OUT: 0.30}  # further from every true one is false
START = 9  # true events that a start may take: the eight of the contract, and one cut by the start


def _pairs(true, sent, reach):
    """Each true time with at most one sent one, nearest pairs first: their indices."""
    near = [(abs(s - true[i]), i, j) for j, s in enumerate(sent)
            for i in range(max(0, np.searchsorted(true, s) - 1), min(len(true), np.searchsorted(true, s) + 1))]
    taken_true, taken_sent, pairs = set(), set(), []
    for off, i, j in sorted(near):
        if off <= reach and i not in taken_true and j not in taken_sent:
            taken_true.add(i)
            taken_sent.add(j)
            pairs.append((i, j))
    return pairs


BASE_MS = 100.0  # added to both sensors' delays, so that no true one is below 0


def wrong_ms(seed: int) -> tuple[float, float]:
    """By how much the pulse's and the breath's true delay differ from their files, ms: as much as the files say. Over 20 seeds a
    normal distribution with the file's `delay_error_ms`, taken at 20 even steps, so that no luck of the draw decides."""
    return tuple(NormalDist().inv_cdf(((seed * step) % SEEDS + 0.5) / SEEDS) * facts.delay_error_ms
                 for step, facts in ((7, PULSE), (3, BREATH)))


def drawn(script: Script, seed: int) -> tuple[simbody.Body, bodyref.SensorFacts, bodyref.SensorFacts]:
    """A session of `SECONDS` with sensors that are wrong by `wrong_ms`, and what the finder is given as their files."""
    pulse, breath = (replace(f, delay_ms=f.delay_ms + BASE_MS) for f in (PULSE, BREATH))
    truly = (replace(f, delay_ms=f.delay_ms + wrong) for f, wrong in zip((pulse, breath), wrong_ms(seed)))
    return _body(script, SECONDS, seed, *truly), pulse, breath


def owed_of(true: np.ndarray, kind: Kind, script: Script) -> np.ndarray:
    """Which true events are owed: all but the first nine, those of the last two seconds, which may be found after the end, and
    for a breath those from a drop of juice to the ninth after it dried, which were not sent when the limits were set. (They may
    be now: a short break keeps what was usual. The rule stays, so that the numbers can be compared.)"""
    owed = (np.arange(len(true)) >= START) & (true < SECONDS - 2.0)
    for e in script.events:
        if e.kind == "juice" and kind is not Kind.BEAT:
            dry = int(np.searchsorted(true, e.end_s))
            owed &= (true < e.start_s - 0.5) | (np.arange(len(true)) >= dry + START)
    return owed


def _session(seed: int) -> dict:
    """One seed's standard session: for each kind its counts, how far each found event was off, and its stated error."""
    script = simbody.standard(SECONDS, seed)
    body, pulse, breath = drawn(script, seed)
    out = {}
    code = body.volts["BARCODE_RAW"]
    for channel, facts, settings, kinds in (
            ("PULSE", pulse, HEART, {Kind.BEAT: body.beats_s}),
            ("BREATH", breath, BREATHS, {Kind.BREATH_IN: body.breath_in_s, Kind.BREATH_OUT: body.breath_out_s})):
        run = Foretold(body.volts[channel], CARD.rate_hz, facts, settings, code, body.gaps)
        with tempfile.TemporaryDirectory() as folder:
            even = _cpp(Path(folder), channel, body.volts, body.gaps, facts, settings, block_frames=run.group)
            furthest = assert_same(even, run)
            assert_foretells_the_same(even, run)
            late = arrivals(np.random.default_rng([seed, 23]).uniform(0, 5, 60_000), 20)  # blocks of 10 ms
            uneven = _cpp(Path(folder), channel, body.volts, body.gaps, facts, settings, block_frames=20, late_ns=late)["events"]
            assert len(uneven) == len(run.events)
        for kind, true in kinds.items():
            events = [e for e in run.events if e.kind is kind]
            pairs = _pairs(true, [e.time_s for e in events], REACH_S[kind])
            owed = owed_of(true, kind, script)
            halves = [said for k, said in run.halves if k is kind and said is not None and said.time_s < SECONDS - 1]
            foretold = [e for e in events if e.next_s is not None and e.next_s < SECONDS - 1]
            told = [(e[2] - START_NS) / 1e9 for e in uneven if e[0] == kind]
            out[kind] = {
                "owed": int(owed.sum()), "found": sum(bool(owed[i]) for i, _ in pairs), "sent": len(events),
                "false": len(events) - len(pairs), "cpp_ns": furthest, "off": [(events[j].time_s - true[i]) * 1000 for i, j in pairs],
                "off_uneven": [(told[j] - true[i]) * 1000 for i, j in pairs], "stated": [events[j].error_ms for _, j in pairs], "late": [e.found_s - e.time_s - BASE_MS / 1000 for e in events],
                "next_off": _off_ms([e.next_s for e in foretold], true).tolist(), "next_stated": [e.next_error_ms for e in foretold],
                "ahead": [round((e.next_s - e.time_s) / (e.period_ms / 1000)) for e in foretold],
                "half_off": _off_ms([h.time_s for h in halves], (true[1:] + true[:-1]) / 2).tolist(),
                "half_stated": [h.error_ms for h in halves],
                "measured": sum(s.end_s - s.start_s for s in run.spans if s.why is Why.NONE)}
    return out


def standard_session(workers: int = 3, seeds=range(SEEDS)) -> dict[Kind, dict[str, float]]:
    """All seeds' sessions together, by kind."""
    with ProcessPoolExecutor(workers) as pool:
        seeds = list(pool.map(_session, seeds))
    out = {}
    for kind in Kind:
        of = [s[kind] for s in seeds]
        total = Counter()
        for s in of:
            total.update({k: s[k] for k in ("owed", "found", "sent", "false", "measured")})
        off, off_uneven, stated, late, next_off, next_stated, ahead, half_off, half_stated = (
            np.array([x for s in of for x in s[k]])
            for k in ("off", "off_uneven", "stated", "late", "next_off", "next_stated", "ahead", "half_off", "half_stated"))
        out[kind] = {
            "true": total["owed"], "found": total["found"] / total["owed"], "false": total["false"] / total["sent"],
            "near": float((np.abs(off) <= WITHIN_MS[kind]).mean()), "p95_ms": float(np.percentile(np.abs(off), 95)),
            "middle_ms": float(np.median(off)), "covered": float((np.abs(off) <= 2 * stated).mean()),
            "near_uneven": float((np.abs(off_uneven) <= WITHIN_MS[kind]).mean()),
            "covered_uneven": float((np.abs(off_uneven) <= 2 * stated).mean()),
            "cpp_ns": max(s["cpp_ns"] for s in of), "least_found": min(s["found"] / s["owed"] for s in of), "stated_ms": float(np.median(stated)),
            "measured": total["measured"] / (SECONDS * len(seeds)), "late_s": float(np.median(late)),
            "late_p95_s": float(np.percentile(late, 95)), "next_p95_ms": float(np.percentile(np.abs(next_off), 95)),
            "next_stated_ms": float(np.median(next_stated)),
            "next_covered": float((np.abs(next_off) <= 2 * next_stated).mean()),
            "ahead": {int(n): round(float((ahead == n).mean()), 3) for n in np.unique(ahead)},
            "half_p95_ms": float(np.percentile(np.abs(half_off), 95)), "half_stated_ms": float(np.median(half_stated)),
            "half_covered": float((np.abs(half_off) <= 2 * half_stated).mean())}
    return out


def test_the_standard_session_keeps_its_limits():
    """With blocks that arrive evenly, and with each late by 0 to 5 ms."""
    for kind, said in standard_session().items():
        assert said["true"] > 5000, kind.name
        assert said["cpp_ns"] < NEAR_NS, (kind.name, said)
        assert said["found"] >= FOUND, (kind.name, said)
        assert said["false"] <= FALSE, (kind.name, said)
        assert said["near"] >= NEAR, (kind.name, said)
        assert COVERED[0] <= said["covered"] <= COVERED[1], (kind.name, said)
        assert said["near_uneven"] >= NEAR and COVERED[0] <= said["covered_uneven"] <= COVERED[1], (kind.name, said)
