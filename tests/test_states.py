"""States and the animal's usual (`docs/contracts/states.md`): drowsy and restless, judged against the animal's own
usual. Every run goes through C++ (`xspectator_replay --states`) and the Python reference (`wl_xspectator.statesref`),
which must send the same bytes for every set and save the same usual. Runs put one set in each 50 ms step, so each
set's states are seen."""

from __future__ import annotations

import json
import math
import re
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

import signals_replay as rp
from wl_xspectator import linesref, message, pagemsg, signalsref, simrig, statesref

ON, OFF, NM = 1, 0, 2
STEP_NS = 50_000_000
EXAMPLE = rp.FIXTURES / "states" / "example.toml"
DAY = "2026-12-24"
ANIMAL = rp.ANIMAL
HOLD = 100  # sets: SHORT's hold_s at the small rig's 100 a second
TODAY = 600  # sets: SHORT's today_min
SHORT = {"hold_s = 60.0": "hold_s = 1.0", "today_min = 10.0": "today_min = 0.1"}
LAB = 1_766_102_400_000_000_000
FACES, BODY_L, BODY_R = (0, 1), 2, 3
FEATURE = signalsref.FEATURES.index("shaking")
LIMBS = ("hand_l", "hand_r", "elbow_l", "elbow_r", "hip_l", "hip_r")


def _run(*events, seconds=5.0, rig=rp.SMALL_RIG) -> simrig.SimRun:
    return simrig.draw(simrig.Script(events), rig, seconds, 7)


def _states_file(tmp_path: Path, changes: dict | None = None) -> Path:
    """The fixture with short holds, and `changes` made in its text."""
    text = EXAMPLE.read_text()
    for old, new in {**SHORT, **(changes or {})}.items():
        assert old in text, old
        text = text.replace(old, new)
    path = tmp_path / "states.toml"
    path.write_text(text)
    return path


def _table(run) -> message.Table:
    return signalsref.table_of(run, signalsref.signal_names(rp.SIGNALS))


def _set(run, path: Path, signal_file: Path = rp.SIGNALS) -> statesref.StateSet:
    table = _table(run)
    return statesref.load_states(path, table, signalsref.load(signal_file, table))


def _inputs(run, db=0.0) -> rp.Inputs:
    """The run's truth, one set in each step, with `db` as the shaking feature (0 dB: a value of 1)."""
    features = np.full((run.sets, len(signalsref.FEATURES)), -30.0, np.float32)
    features[:, FEATURE] = db
    inputs = rp.inputs_of(run, features=features)
    inputs.start_ns[:] = inputs.sets.astype(np.int64) * STEP_NS + 1_000_000
    inputs.end_ns[:] = inputs.start_ns + 1_000_000
    return inputs


def _column(run, slot: int, name: str) -> int:
    return sum(len(n) for n in run.names[:slot]) + run.names[slot].index(name)


def _lids(run, inputs, shut) -> None:
    """Shuts the lids in the sets of `shut`, and keeps the eyes seen: a drowsy animal's, not a hidden one's."""
    for slot in FACES:
        for eye, lid in (("eye_l", "lid_l"), ("eye_r", "lid_r")):
            e, l = _column(run, slot, eye), _column(run, slot, lid)
            inputs.keypoints[:, [e, l], 2] = 1.0
            inputs.keypoints[shut, l, :2] = inputs.keypoints[shut, e, :2] - (0.0, 1.0)


def _hide(inputs, slot: int, sets, why_status: int = 2) -> None:
    inputs.status[sets, slot] = why_status


def _db(value: float) -> float:
    return 20 * math.log10(value)


def _usual_file(tmp_path: Path, state_set, sessions=5, shaking=(1.0,), movement=None, settings=None) -> Path:
    """A usual of `sessions` sessions, each with these minute values."""
    sources = {"shaking": {"settings": settings or state_set.shaking_settings, "minutes": list(shaking)}}
    for m in state_set.movement if movement else ():
        sources[m.name] = {"settings": settings or m.settings, "minutes": list(movement)}
    path = tmp_path / "usual.json"
    path.write_text(json.dumps({"v": 1, "animal": ANIMAL, "sessions": [{"day": f"2026-12-{i + 1:02}", "sources": sources}
                                                     for i in range(sessions)]}))
    return path


def _messages(run, inputs, signal_set, table, judge, lab, said=None) -> list[bytes]:
    """The table and each step's message but the last, all of it Python; its signals are those `said`, or off."""
    page_table = linesref.page_table(signal_set, table, rp.STEPS_RUN)
    lines, steps = linesref.Lines(signal_set), linesref.Steps(signal_set, STEP_NS, table.head)
    cuts = np.cumsum([0] + [len(n) for n in run.names])
    out = [pagemsg.pack_table(page_table)]
    for i, number in enumerate(inputs.sets):
        signals = tuple(message.SignalState(int(a), int(b), 0) for a, b in zip(said.state[i], said.why[i])) if said \
            else (message.SignalState(0, 0, 0),) * len(signal_set.rules)
        slots = tuple(inputs.keypoints[i, a:b] for a, b in zip(cuts, cuts[1:]))
        mid = int(inputs.start_ns[i] + (inputs.end_ns[i] - inputs.start_ns[i]) // 2)
        record = message.Record(int(number), mid, 0, int(lab[i]), 0, 0, 0, 0b11111, tuple(inputs.status[i]), slots, (),
                                signals, tuple(inputs.features[i]))
        step = steps.add(record, lines.step(inputs.keypoints[i], inputs.status[i], inputs.features[i]))
        if step is not None:
            out.append(pagemsg.pack_step(rp.filled(step, page_table, judge.now())))
        judge.step(record)
    return out


def _python(run, inputs, states_file: Path, lab, kind=statesref.States) -> list:
    """Each set's three states but the last set's, as this Python judge of an animal with no usual says them."""
    table = _table(run)
    signal_set = signalsref.load(rp.SIGNALS, table)
    judge = kind(statesref.load_states(states_file, table, signal_set), statesref.Usual(), run.rate_hz, rp.signals_rig(run))
    return [pagemsg.unpack(m).states for m in _messages(run, inputs, signal_set, table, judge, lab)[1:]]


def _both(tmp_path: Path, run, inputs, states_file: Path, usual_file: Path | None = None, day=None, lab_ns=None,
          signal_file: Path = rp.SIGNALS):
    """What C++ and Python both say: each set's three states but the last set's, and what C++ wrote on stderr."""
    table = _table(run)
    signal_set = signalsref.load(signal_file, table)
    state_set = statesref.load_states(states_file, table, signal_set)
    try:
        usual = statesref.load_usual(usual_file, state_set, ANIMAL) if usual_file else statesref.Usual()
        usable = True
    except statesref.UsualError:
        usual, usable = statesref.Usual(), False
    judge = statesref.States(state_set, usual, run.rate_hz, rp.signals_rig(run))
    steps_file = tmp_path / "steps.jsonl"
    lab = np.zeros(len(inputs.sets), np.int64) if lab_ns is None else lab_ns
    said = rp.cpp(tmp_path, signal_file, table, run.rate_hz, inputs, steps_file=steps_file, lab_ns=lab,
                  states_file=states_file, usual_file=usual_file, day=day, every=rp.signals_rig(run).every)

    expected = _messages(run, inputs, signal_set, table, judge, lab, said)
    got = steps_file.read_bytes().splitlines()
    assert len(got) == len(expected), f"C++ wrote {len(got)} messages, Python {len(expected)}"
    for n, (a, b) in enumerate(zip(got, expected)):
        assert a == b, f"message {n}: C++ {pagemsg.unpack(a).states} against {pagemsg.unpack(b).states}"
    if day is not None and usable:
        assert statesref.load_usual(usual_file, state_set, ANIMAL) == judge.close(day), "the saved usuals differ"
    return [pagemsg.unpack(m).states for m in got[1:]], said.errors


def _out(states, which: int, sets=slice(None)) -> set:
    """What was out, as {(source, why), ...} of each of these sets."""
    return {frozenset((o.source, o.why) for o in s[which].out) for s in states[sets]}


def _usuals(states, sets=slice(None)) -> set:
    return {s[1].usual for s in states[sets]}


def _of(states, which: int, sets=slice(None)) -> set:
    return {(s[which].state, s[which].why) for s in states[sets]}


def test_cpp_and_python_agree(tmp_path):
    """Fifty simulated seconds with each state, each lost input, sets that never came, and lab time coming and going."""
    run = _run(simrig.Event("move", 12.0, 16.0), simrig.Event("blink", 3.0, 3.2), seconds=50.0)
    rng = np.random.default_rng(5)
    inputs = _inputs(run, rng.normal(0.0, 0.5, run.sets))
    shut = np.zeros(run.sets, bool)
    shut[2000:2400] = shut[2900:3300] = True
    shut[2500:2510] = shut[2540:2550] = True  # blinks while the state ends
    _lids(run, inputs, shut)
    inputs.features[1800:2100, FEATURE] = 12.0
    inputs.features[2200:2260, FEATURE] = math.nan
    inputs.features[2300:2302, FEATURE] = (math.inf, -math.inf)
    inputs.keypoints[rng.random(inputs.keypoints.shape[:2]) < 0.02, 2] = 0.3  # single points under their floor
    inputs.keypoints[700:705, _column(run, BODY_L, "shoulder_l")] = inputs.keypoints[
        700:705, _column(run, BODY_L, "shoulder_r")]
    for slot, sets, status in ((2, slice(2600, 2900), 1), (3, slice(2700, 2800), 3), (0, slice(3000, 3050), 4),
                               (1, slice(3000, 3050), 2), (0, slice(3400, 3700), 1), (1, slice(3400, 3700), 1)):
        _hide(inputs, slot, sets, status)
    inputs.status[4000:4300] = 2
    inputs.features[4000:4300, FEATURE] = math.nan
    lab = LAB + inputs.start_ns
    lab[2050:2150] = 0
    keep = rng.random(run.sets) > 0.01
    keep[4400:4675] = False  # more than two holds, and not a whole number of them
    for name in ("sets", "start_ns", "end_ns", "status", "keypoints", "features"):
        setattr(inputs, name, getattr(inputs, name)[keep])
    inputs.sets += 5  # a run need not start at set 0
    path = _states_file(tmp_path)
    usual = _usual_file(tmp_path, _set(run, path), movement=(0.05, 0.06, 0.07), shaking=(0.9, 1.0, 1.2))
    states, errors = _both(tmp_path, run, inputs, path, usual, DAY, lab[keep])

    assert errors == ""
    assert _of(states, 0) >= {(ON, 0), (OFF, 0), (NM, 1), (NM, 7)}
    assert _of(states, 1) >= {(ON, 0), (OFF, 0), (NM, 8), (NM, 1)}
    assert _of(states, 2) == {(NM, 6)}
    passed = {(s.source, s.against) for step in states for s in step[1].sources}
    assert passed >= {(n, a) for n in ("body_left", "body_right", "shaking") for a in ("sessions", "today")}
    assert {step[0].since_lab_us > 0 for step in states if step[0].state == ON} == {True, False}
    kept = json.loads(usual.read_text())["sessions"]
    assert len(kept) == 5 and kept[-1]["day"] == DAY and kept[0]["day"] == "2026-12-02"
    assert len(kept[-1]["sources"]["shaking"]["minutes"]) > 30


# ---- Drowsy ---------------------------------------------------------------------------------------------------------


def test_drowsy_begins_and_ends_after_its_hold(tmp_path):
    run = _run(seconds=8.0)
    inputs = _inputs(run)
    shut = np.zeros(run.sets, bool)
    shut[200:400] = True
    _lids(run, inputs, shut)
    lab = LAB + inputs.start_ns
    states, _ = _both(tmp_path, run, inputs, _states_file(tmp_path), lab_ns=lab)
    assert _of(states, 0, slice(0, 300)) == {(OFF, 0)} == _of(states, 0, slice(500, None))
    assert _of(states, 0, slice(300, 500)) == {(ON, 0)}
    assert {s[0].since_lab_us for s in states[300:500]} == {int(lab[300]) // 1000}
    assert states[300][0].sources == (pagemsg.PageSource("face_left", None, None),
                                      pagemsg.PageSource("face_right", None, None))


def test_a_blink_is_not_drowsy(tmp_path):
    """Neither one blink nor many: an open eye between them starts the hold over. And once drowsy, an animal that wakes
    and blinks is not drowsy for ever."""
    run = _run(seconds=12.0)
    inputs = _inputs(run)
    shut = np.zeros(run.sets, bool)
    shut[50:70] = True
    for start in range(100, 500, 50):
        shut[start : start + 45] = True  # shut nine tenths of the time, never for the hold
    shut[600:750] = True
    for start in range(760, 1200, 30):
        shut[start : start + 5] = True
    _lids(run, inputs, shut)
    states, _ = _both(tmp_path, run, inputs, _states_file(tmp_path))
    assert _of(states, 0, slice(0, 700)) == {(OFF, 0)}
    assert _of(states, 0, slice(700, 850)) == {(ON, 0)}
    assert _of(states, 0, slice(860, None)) == {(OFF, 0)}


@pytest.mark.parametrize("slot, name", [(0, "lid_l"), (0, "lid_r"), (1, "lid_l")])
def test_one_open_eye_is_not_drowsy(tmp_path, slot, name):
    run = _run()
    inputs = _inputs(run)
    _lids(run, inputs, np.ones(run.sets, bool))
    lid = _column(run, slot, name)
    inputs.keypoints[:, lid, 1] -= 8.0
    states, _ = _both(tmp_path, run, inputs, _states_file(tmp_path))
    assert _of(states, 0) == {(OFF, 0)}
    inputs.keypoints[:, lid, 2] = 0.1  # that eye hidden: the others judge
    states, _ = _both(tmp_path, run, inputs, _states_file(tmp_path))
    assert _of(states, 0, slice(HOLD, None)) == {(ON, 0)}
    # A camera with one eye seen judges; the right one has no other.
    assert _out(states, 0) == {frozenset({("face_right", 7)} if slot == 1 else ())}


def test_a_face_camera_out_is_named(tmp_path):
    run = _run()
    inputs = _inputs(run)
    _hide(inputs, 0, slice(100, None), 3)
    states, _ = _both(tmp_path, run, inputs, _states_file(tmp_path))
    assert _of(states, 0) == {(OFF, 0)}
    assert _out(states, 0, slice(0, 100)) == {frozenset()}
    assert _out(states, 0, slice(100, None)) == {frozenset({("face_left", 2)})}
    assert _out(states, 2) == {frozenset()} and {s[k].usual for s in states for k in (0, 2)} == {()}


def test_hidden_lids_are_not_measured(tmp_path):
    run = _run(seconds=8.0)
    inputs = _inputs(run)
    _lids(run, inputs, np.ones(run.sets, bool))
    lids = [_column(run, slot, name) for slot in FACES for name in ("lid_l", "lid_r")]
    for cut in (slice(200, 210), slice(400, 600)):
        for lid in lids:
            inputs.keypoints[cut, lid, 2] = 0.1
    _hide(inputs, 0, slice(500, 600), 3)  # the lamp of one, the likelihood of the other: the lowest why
    states, _ = _both(tmp_path, run, inputs, _states_file(tmp_path))
    assert _of(states, 0, slice(200, 210)) == {(NM, 7)}
    assert _of(states, 0, slice(210, 400)) == {(ON, 0)}, "a short gap does not forget what was held"
    assert _of(states, 0, slice(400, 500)) == {(NM, 7)} and _of(states, 0, slice(500, 600)) == {(NM, 2)}
    assert _of(states, 0, slice(600, 700)) == {(OFF, 0)}, "after a whole hold unseen, it must be judged anew"
    assert _of(states, 0, slice(700, None)) == {(ON, 0)}


def test_two_glimpses_of_a_shut_eye_are_not_drowsy(tmp_path):
    run = _run()
    inputs = _inputs(run)
    _lids(run, inputs, np.ones(run.sets, bool))
    seen = np.arange(run.sets) % 60 < 5
    _hide(inputs, 0, ~seen)
    _hide(inputs, 1, ~seen)
    states, _ = _both(tmp_path, run, inputs, _states_file(tmp_path))
    assert _of(states, 0) == {(OFF, 0), (NM, 1)}


# ---- A camera that is not due ---------------------------------------------------------------------------------------


def _shut_lids(run, inputs, start: int, end: int) -> None:
    shut = np.zeros(run.sets, bool)
    shut[start:end] = True
    due = inputs.status[:, :2] == 0
    _lids(run, inputs, shut)
    for slot in FACES:
        first = _column(run, slot, run.names[slot][0])
        inputs.keypoints[~due[:, slot], first : first + len(run.names[slot])] = (math.nan, math.nan, 0.0)


@pytest.mark.parametrize("every", [{0: 2, 1: 2}, {1: 2}, {0: 3, 1: 2}])
def test_drowsy_is_the_same_with_face_cameras_not_due(tmp_path, every):
    """Lids shut from set 204 to 402: it holds hold_s after that, not twice as long, and no set between names a camera out
    or an eye open."""
    run = _run(seconds=8.0, rig=rp.rig_with(every))
    inputs = _inputs(run)
    _shut_lids(run, inputs, 204, 402)
    states, _ = _both(tmp_path, run, inputs, _states_file(tmp_path))
    on = [i for i, s in enumerate(states) if s[0].state == ON]
    assert on == list(range(on[0], on[-1] + 1)) and 304 <= on[0] <= 304 + 6 and 501 <= on[-1] <= 501 + 6
    assert _of(states, 0) == {(ON, 0), (OFF, 0)} and _out(states, 0) == {frozenset()}


def test_one_open_eye_of_a_camera_at_half_rate_is_not_drowsy(tmp_path):
    """In a set only the left camera is due in, the right eye is as it was last seen: open."""
    run = _run(rig=rp.rig_with({1: 2}))
    inputs = _inputs(run)
    _shut_lids(run, inputs, 0, run.sets)
    inputs.keypoints[:, _column(run, 1, "lid_l"), 1] -= 8.0
    states, _ = _both(tmp_path, run, inputs, _states_file(tmp_path))
    assert _of(states, 0) == {(OFF, 0)}


def test_an_eye_whose_due_set_never_came_is_not_as_it_was(tmp_path):
    """The right camera in each second set. When its set 100 never comes, set 101 knows nothing newer of the right eye than set
    98, two of its pictures ago: it is out until 102, no data."""
    run = _run(rig=rp.rig_with({1: 2}))
    inputs = _inputs(run)
    gone = np.flatnonzero(inputs.sets == 100)
    for name in ("sets", "start_ns", "end_ns", "status", "keypoints", "features"):
        setattr(inputs, name, np.delete(getattr(inputs, name), gone, axis=0))
    states, _ = _both(tmp_path, run, inputs, _states_file(tmp_path))
    said = dict(zip(inputs.sets.tolist(), (s[0] for s in states)))
    assert [(o.source, o.why) for o in said[101].out] == [(run.roles[1], 8)]
    assert not said[99].out and not said[102].out and not said[103].out


@pytest.mark.parametrize("came", [True, False])
def test_half_the_sets_means_half_of_those_due(tmp_path, came):
    """Cameras at half rate that lose a third of their frames have a third of all sets measured, but two thirds of those
    due: the lids and the movement are judged as at full rate. With two thirds lost they are not. The sets no camera is due in
    say nothing, whether or not they came."""
    calm = dict(shaking=(1.0,), movement=(0.2,))  # above what the noise alone moves
    for lost, judged in ((1, True), (2, False)):
        run = _run(seconds=6.0, rig=rp.rig_with(dict.fromkeys((0, 1, 2, 3), 2)))
        inputs = _inputs(run, math.nan)  # the shaking is out: movement alone judges
        _shut_lids(run, inputs, 0, run.sets)
        for slot in range(4):
            _hide(inputs, slot, (inputs.sets % 2 == 0) & (inputs.sets // 2 % 3 < lost), 1)
        if not came:
            for name in ("sets", "start_ns", "end_ns", "status", "keypoints", "features"):
                setattr(inputs, name, getattr(inputs, name)[::2])
        states = _judged(tmp_path, run, inputs, **calm)
        assert _of(states, 0, slice(HOLD + 10, None)) == ({(ON, 0), (NM, 1)} if judged else {(OFF, 0), (NM, 1)})
        assert _of(states, 1, slice(HOLD + 10, None)) == ({(OFF, 0)} if judged else {(NM, 1)})


def test_the_usual_is_kept_at_half_rate(tmp_path):
    """Each minute has half its sets due and all of those measured: it is kept, as large as at full rate."""
    kept = {}
    for name, rig in (("full", rp.SMALL_RIG), ("half", rp.rig_with({2: 2, 3: 2}))):
        run = _run(simrig.Event("move", 0.0, 8.0), seconds=8.0, rig=rig)
        path = _states_file(tmp_path)
        usual = tmp_path / f"{name}.json"
        _both(tmp_path, run, _inputs(run), path, usual, DAY)
        kept[name] = json.loads(usual.read_text())["sessions"][-1]["sources"]["body_left"]["minutes"]
    assert len(kept["half"]) == len(kept["full"]) == 8
    assert np.allclose(kept["half"], kept["full"], rtol=0.1)


# ---- Restless -------------------------------------------------------------------------------------------------------


def _judged(tmp_path, run, inputs, changes=None, **usual):
    path = _states_file(tmp_path, changes)
    return _both(tmp_path, run, inputs, path, _usual_file(tmp_path, _set(run, path), **usual))[0]


def test_a_burst_shorter_than_half_the_hold_is_not_restless(tmp_path):
    """At any moment of the session, its first seconds too."""
    for start in (0, 20, 250):
        run = _run()
        inputs = _inputs(run)
        inputs.features[start : start + HOLD // 2 - 1, FEATURE] = 20.0
        assert _of(_judged(tmp_path, run, inputs), 1, slice(HOLD, None)) == {(OFF, 0)}, start
    inputs.features[250 : 250 + HOLD // 2 + 1, FEATURE] = 20.0
    assert (ON, 0) in _of(_judged(tmp_path, run, inputs), 1)


def test_either_source_is_enough_and_is_named(tmp_path):
    run = _run(simrig.Event("move", 2.0, 4.0), seconds=10.0)
    inputs = _inputs(run)
    inputs.features[600:800, FEATURE] = 20.0
    states = _judged(tmp_path, run, inputs, changes={"today_min = 0.1": "today_min = 10.0"}, movement=(0.06,))
    names = [{s.source for s in step[1].sources} for step in states]
    assert names[350] == {"body_left", "body_right"} and names[750] == {"shaking"} and names[150] == set()
    assert states[350][1].state == ON == states[750][1].state and states[550][1].state == OFF


def test_with_one_camera_lost_the_others_judge(tmp_path):
    """The lost one ends nothing by itself while another is above, and the state still begins with it lost."""
    run = _run(simrig.Event("move", 2.0, 6.0), seconds=10.0)
    inputs = _inputs(run)
    _hide(inputs, BODY_L, slice(400, 1000))
    lab = LAB + inputs.start_ns
    path = _states_file(tmp_path, {"today_min = 0.1": "today_min = 10.0"})
    usual = _usual_file(tmp_path, _set(run, path), movement=(0.06,))
    states, _ = _both(tmp_path, run, inputs, path, usual, lab_ns=lab)
    assert {s.source for s in states[390][1].sources} == {"body_left", "body_right"}
    assert {s.source for s in states[500][1].sources} == {"body_right"}
    assert states[500][1].since_lab_us == states[390][1].since_lab_us > 0
    assert _of(states, 1, slice(700, None)) == {(OFF, 0)}
    # It says so: calm without one camera is not calm with all.
    assert _out(states, 1, slice(HOLD, 440)) == {frozenset()}
    assert _out(states, 1, slice(460, None)) == {frozenset({("body_left", 1)})}
    assert _usuals(states, slice(HOLD, None)) == {("past",)}


def test_both_cameras_lost_and_the_shaking_calm_says_both_are_out(tmp_path):
    run = _run()
    inputs = _inputs(run)
    _hide(inputs, BODY_L, slice(None))
    _hide(inputs, BODY_R, slice(None), 3)
    states = _judged(tmp_path, run, inputs, movement=(0.06,))
    assert _of(states, 1, slice(HOLD, None)) == {(OFF, 0)}
    assert _out(states, 1, slice(HOLD, None)) == {frozenset({("body_left", 1), ("body_right", 2)})}


def test_a_source_with_no_usual_is_out_while_another_judges(tmp_path):
    """The shaking has its five sessions; the movement, of a new model, has none yet: it is not judged."""
    run = _run(seconds=8.0)
    states = _judged(tmp_path, run, _inputs(run))
    learning = frozenset({("body_left", 9), ("body_right", 9)})
    assert _out(states, 1, slice(HOLD, TODAY - 1)) == {learning}
    assert _usuals(states, slice(HOLD, TODAY - 1)) == {("past",)}
    assert _out(states, 1, slice(TODAY, None)) == {frozenset()}
    assert _usuals(states, slice(TODAY, None)) == {("past", "today")}


def test_a_young_session_has_every_source_out(tmp_path):
    run = _run(seconds=2.0)
    states = _judged(tmp_path, run, _inputs(run), movement=(0.06,))
    assert _of(states, 1, slice(5, HOLD - 1)) == {(NM, 8)} and _usuals(states, slice(5, HOLD - 1)) == {()}
    assert _out(states, 1, slice(5, HOLD - 1)) == {frozenset((n, 8) for n in ("body_left", "body_right", "shaking"))}


def test_all_sources_out_is_not_measured(tmp_path):
    run = _run(seconds=6.0)
    inputs = _inputs(run)
    _hide(inputs, BODY_L, slice(200, None), 3)
    _hide(inputs, BODY_R, slice(200, None), 4)
    inputs.features[200:, FEATURE] = math.nan
    states = _judged(tmp_path, run, inputs, movement=(0.06,))
    assert _of(states, 1, slice(HOLD, 240)) == {(OFF, 0)}
    assert _of(states, 1, slice(260, None)) == {(NM, 2)}, "the lowest why: a lamp, before the model and the sound"
    # Out from the start, for an animal with no usual: what is out wins over "learning".
    inputs = _inputs(run, math.nan)
    inputs.status[:] = 2
    states, _ = _both(tmp_path, run, inputs, _states_file(tmp_path))
    assert _of(states, 1) == {(NM, 1)}


def test_a_new_animal_is_learning_then_judged_by_today(tmp_path):
    run = _run(seconds=10.0)
    inputs = _inputs(run)
    inputs.features[800:, FEATURE] = _db(2.0)
    states, errors = _both(tmp_path, run, inputs, _states_file(tmp_path), tmp_path / "usual.json", DAY)
    assert errors == "", "no file is a new animal, not a fault"
    assert _of(states, 1, slice(1, TODAY - 1)) == {(NM, 9)}
    assert _of(states, 1, slice(TODAY - 1, 800)) == {(OFF, 0)}
    assert _usuals(states, slice(0, TODAY - 1)) == {()} and _usuals(states, slice(TODAY - 1, None)) == {("today",)}
    assert states[-1][1].sources == (pagemsg.PageSource("shaking", "today", pytest.approx(2.0, abs=1e-4)),)
    kept = json.loads((tmp_path / "usual.json").read_text())["sessions"]
    assert [s["day"] for s in kept] == [DAY] and len(kept[0]["sources"]["shaking"]["minutes"]) == 10


LATE = {"today_min = 0.1": "today_min = 0.17", "shaking = true": "shaking = false"}  # ten minutes of HOLD sets and a bit


def _lab(inputs) -> np.ndarray:
    """Lab time as the cameras keep it, a set each 10 ms."""
    return LAB + inputs.sets.astype(np.int64) * 10_000_000


def _froms(states, sets=slice(None)) -> set:
    return {s[1].today_from_us for s in states[sets]}


def _start(minute: int) -> int:
    """The lab time at which a minute starts, us."""
    return LAB // 1000 + minute * HOLD * 10_000


def test_today_starts_when_the_cameras_do(tmp_path):
    """Both body cameras out for the first seven minutes: today is the ten after them, and then restless is judged."""
    run = _run(simrig.Event("move", 18.5, 21.0), seconds=21.0)
    inputs = _inputs(run)
    for slot in (BODY_L, BODY_R):
        _hide(inputs, slot, slice(0, 7 * HOLD))
    states, _ = _both(tmp_path, run, inputs, _states_file(tmp_path, LATE), lab_ns=_lab(inputs))
    made = 17 * HOLD - 1
    assert _of(states, 1, slice(0, 7 * HOLD)) == {(NM, 1)}
    assert _of(states, 1, slice(8 * HOLD, made)) == {(NM, 9)} and _froms(states, slice(0, made)) == {None}
    assert _of(states, 1, slice(made, 18 * HOLD)) == {(OFF, 0)}
    assert _froms(states, slice(made, None)) == {_start(7)} and _usuals(states, slice(made, None)) == {("today",)}
    assert states[2050][1].state == ON, "and what passes it is restless"
    assert {s[i].today_from_us for s in states for i in (0, 2)} == {None}


def test_today_is_of_the_kept_minutes_alone_and_never_moves(tmp_path):
    """Every second minute is lost, and those kept differ: today is the first ten kept, whatever comes after."""
    run = _run(seconds=26.0)
    path = _states_file(tmp_path, {"today_min = 0.1": "today_min = 0.17"})
    inputs = _inputs(run)
    for slot in (BODY_L, BODY_R):
        _hide(inputs, slot, slice(None))
    for minute in range(26):
        inputs.features[minute * HOLD:(minute + 1) * HOLD, FEATURE] = _db(1 + minute / 100) if minute % 2 == 0 else math.nan
    inputs.features[20 * HOLD:, FEATURE] = _db(3.0)
    states, _ = _both(tmp_path, run, inputs, path, lab_ns=_lab(inputs))
    made = 19 * HOLD - 1  # minutes 0, 2, ... 18
    assert _usuals(states, slice(0, made)) == {()} and states[made][1].usual == ("today",)
    judged = [s[1] for s in states[made:] if s[1].usual]
    assert {s.today_from_us for s in judged} == {_start(0)}
    (passed,), = {s[1].sources for s in states[21 * HOLD:]}
    assert passed.against == "today" and passed.factor == pytest.approx(3.0 / 1.09, abs=1e-4)


def test_a_source_that_never_has_enough_has_no_today(tmp_path):
    run = _run(seconds=26.0)
    inputs = _inputs(run)
    for slot in (BODY_L, BODY_R):
        for minute in range(9, 26):  # nine kept; of each later one 40 sets
            _hide(inputs, slot, slice(minute * HOLD, minute * HOLD + 60))
    states, _ = _both(tmp_path, run, inputs, _states_file(tmp_path, LATE), lab_ns=_lab(inputs))
    assert _of(states, 1, slice(1, 9 * HOLD)) == {(NM, 9)} and _of(states, 1, slice(9 * HOLD, None)) <= {(NM, 9), (NM, 1)}
    assert _usuals(states) == {()} and _froms(states) == {None}


def test_each_source_has_its_own_start(tmp_path):
    run = _run(seconds=16.0)
    inputs = _inputs(run)
    _hide(inputs, BODY_L, slice(0, 3 * HOLD))
    _hide(inputs, BODY_L, slice(14 * HOLD, None))
    states, _ = _both(tmp_path, run, inputs, _states_file(tmp_path, LATE), lab_ns=_lab(inputs))
    assert states[1018][1].usual == () and states[1019][1].usual == ("today",), "the one on time: 10.2 minutes"
    assert _froms(states, slice(1019, 13 * HOLD - 1)) == {_start(0)}
    assert _out(states, 1, slice(1019, 13 * HOLD - 1)) == {frozenset({("body_left", 9)})}
    assert _froms(states, slice(13 * HOLD - 1, 14 * HOLD)) == {_start(3)}, "the latest of those judged"
    assert _froms(states, slice(14 * HOLD + 60, None)) == {_start(0)}, "the late one is out: not judged"


def test_a_start_at_an_unknown_lab_time_is_not_said(tmp_path):
    run = _run(seconds=12.0)
    inputs = _inputs(run)
    path = _states_file(tmp_path, LATE)
    for unknown, want in ((30, _start(0)), (HOLD, None), (1150, None)):  # sets of the session's first
        lab = _lab(inputs)
        lab[:unknown] = 0
        states, _ = _both(tmp_path, run, inputs, path, lab_ns=lab)
        assert _froms(states, slice(1019, None)) == {want}, unknown


class _AsBefore(statesref.States):
    """The rule until 2026-12-24: today is of the session's first minutes, made once they have passed."""

    def _make_today(self) -> None:
        if not self.today_done and self.last - self.first + 1 >= self.today_sets:
            self.today_done = True
            for source in self.sources:
                assert len(source.minutes) == self.closed_minutes, "this run is to start well"
                self._limit(source, "today", source.minutes[: self.today_minutes])

    today_done = False


@pytest.mark.parametrize("today", [0.1, 0.17])
def test_a_session_that_starts_well_is_judged_as_before(tmp_path, today):
    run = _run(simrig.Event("move", 13.0, 16.0), seconds=20.0)
    inputs = _inputs(run, np.random.default_rng(3).normal(0.0, 0.5, run.sets))
    inputs.features[1700:1900, FEATURE] = 12.0
    _hide(inputs, BODY_L, slice(1200, 1450))
    path = _states_file(tmp_path, {"today_min = 0.1": f"today_min = {today}"})
    now, _ = _both(tmp_path, run, inputs, path, lab_ns=_lab(inputs))  # C++ says the same bytes
    before = _python(run, inputs, path, _lab(inputs), _AsBefore)
    assert _of(now, 1) >= {(ON, 0), (OFF, 0), (NM, 9)}
    plain, before = ([tuple(replace(s, today_from_us=None) for s in states) for states in each] for each in (now, before))
    assert plain == before
    assert _froms(now, slice(round(today * 6000), None)) == {_start(0)}


@pytest.mark.parametrize("seed", range(6))
def test_random_outages_are_judged_alike(tmp_path, seed):
    rng = np.random.default_rng(seed)
    run = _run(simrig.Event("move", 15.0, 18.0), seconds=25.0)
    inputs = _inputs(run, rng.normal(0.0, 0.5, run.sets))
    inputs.sets += int(rng.integers(0, 1000))
    lab = _lab(inputs)

    def stretches(share):
        lost, at = np.zeros(run.sets, bool), 0
        while at < run.sets:
            length = int(rng.integers(10, 400))
            lost[at:at + length] = rng.random() < share
            at += length
        return lost

    for slot in (BODY_L, BODY_R):
        _hide(inputs, slot, stretches(0.4), int(rng.integers(1, 5)))
    if seed % 2:  # cameras not due among it: the body's at half rate, one face camera's at a third
        inputs.status[inputs.sets % 2 > 0, BODY_L : BODY_R + 1] = 5
        inputs.status[inputs.sets % 3 > 0, 1] = 5
        _hide(inputs, 0, stretches(0.4), 5)
    inputs.features[stretches(0.4), FEATURE] = math.nan
    lab[stretches(0.4)] = 0
    keep = ~stretches(0.1)
    for name in ("sets", "start_ns", "end_ns", "status", "keypoints", "features"):
        setattr(inputs, name, getattr(inputs, name)[keep])
    states, _ = _both(tmp_path, run, inputs, _states_file(tmp_path), lab_ns=lab[keep])
    assert ("today",) in _usuals(states)


def test_four_sessions_are_not_enough_five_are(tmp_path):
    run = _run()
    inputs = _inputs(run)
    assert _of(_judged(tmp_path, run, inputs, sessions=4), 1, slice(HOLD, None)) == {(NM, 9)}
    assert _of(_judged(tmp_path, run, inputs, sessions=5), 1, slice(HOLD, None)) == {(OFF, 0)}
    assert _of(_judged(tmp_path, run, inputs, sessions=5), 1, slice(1, HOLD - 1)) == {(NM, 8)}


def test_only_the_last_sessions_count(tmp_path):
    run = _run()
    path = _states_file(tmp_path)
    usual = _usual_file(tmp_path, _set(run, path), sessions=9)
    document = json.loads(usual.read_text())
    for session in document["sessions"][:4]:
        session["sources"]["shaking"]["minutes"] = [100.0] * 50
    usual.write_text(json.dumps(document))
    states, _ = _both(tmp_path, run, _inputs(run, _db(2.0)), path, usual, DAY)
    assert states[-1][1].sources == (pagemsg.PageSource("shaking", "sessions", pytest.approx(2.0, abs=1e-4)),)
    assert len(json.loads(usual.read_text())["sessions"]) == 5


def test_it_says_which_usual_was_passed_and_by_how_much(tmp_path):
    run = _run(seconds=14.0)
    inputs = _inputs(run)
    inputs.features[:700, FEATURE] = _db(3.0)  # today's usual: 3
    inputs.features[700:900, FEATURE] = _db(4.8)
    inputs.features[900:1100, FEATURE] = _db(2.4)
    states = _judged(tmp_path, run, inputs, shaking=(1.8, 2.0, 2.2))  # limit 2 + 3 x 0.2 = 2.6

    def passed(i):
        return {s.against: s.factor for s in states[i][1].sources}

    assert passed(400) == {"sessions": pytest.approx(1.5, abs=1e-3)}
    assert passed(850) == {"sessions": pytest.approx(2.4, abs=1e-3), "today": pytest.approx(1.6, abs=1e-3)}
    assert passed(1050) == {} and states[1050][1].state == OFF


def test_a_still_usual_does_not_make_everything_restless(tmp_path):
    """All minutes equal, so their spread is 0: the least spread stands in for it."""
    run = _run()
    assert _of(_judged(tmp_path, run, _inputs(run, _db(1.05))), 1, slice(HOLD, None)) == {(OFF, 0)}
    assert _of(_judged(tmp_path, run, _inputs(run, _db(1.16))), 1, slice(HOLD, None)) == {(ON, 0)}
    # A usual of nothing but 0 makes no limit, so it is not used.
    still = _judged(tmp_path, run, _inputs(run), shaking=(0.0,))
    assert _of(still, 1, slice(HOLD, None)) == {(NM, 9)}


def test_a_usual_of_other_settings_is_not_used(tmp_path):
    run = _run()
    inputs = _inputs(run, _db(2.0))
    assert _of(_judged(tmp_path, run, inputs, settings="0" * 64), 1, slice(HOLD, None)) == {(NM, 9)}
    # Every setting of a movement, and its camera's model, is in its hash; shaking has the hold and its sound's.
    path = _states_file(tmp_path)
    base = _set(run, path)
    movement = 'name = "body_left"\ncamera = "body_left"\n'
    for old, new in {"window_ms = 100.0": "window_ms = 120.0", "[restless]\nhold_s = 1.0": "[restless]\nhold_s = 2.0",
                     '"hip_l", "hip_r"]': '"hip_l"]', '["shoulder_l", "shoulder_r"]': '["hip_l", "hip_r"]',
                     movement: movement.replace('camera = "body_left"', 'camera = "face_left"')}.items():
        text = path.read_text()
        assert old in text, old
        text = text.replace(old, new)
        if "face_left" in new:
            text = text.replace(str(list(LIMBS)).replace("'", '"'), '["nose", "chin"]', 1).replace(
                '["shoulder_l", "shoulder_r"]', '["eye_l", "eye_r"]', 1)
        (tmp_path / "other.toml").write_text(text)
        other = _set(run, tmp_path / "other.toml")
        assert other.movement[0].settings != base.movement[0].settings, new
        assert (other.shaking_settings != base.shaking_settings) == ("hold_s" in new)
    names = signalsref.signal_names(rp.SIGNALS)
    sound = signalsref.load(rp.SIGNALS, _table(run))
    model = statesref.load_states(path, signalsref.table_of(run, names, model="truth@2"), sound)
    assert model.movement[0].settings != base.movement[0].settings


@pytest.mark.parametrize("key, value", [("shaking_high_pass_hz", 6.0), ("window_ms", 12.0)])
def test_a_usual_of_shaking_heard_otherwise_is_not_used(tmp_path, key, value):
    """The sound's own settings change what the feature means, so its old minutes do not count."""
    run = _run()
    path = _states_file(tmp_path)
    text, count = re.subn(rf"(?m)^{key} = \S+", f"{key} = {value}", rp.SIGNALS.read_text(), count=1)
    assert count == 1
    (tmp_path / "signals.toml").write_text(text)
    base, other = _set(run, path), _set(run, path, tmp_path / "signals.toml")
    assert other.shaking_settings != base.shaking_settings
    assert [m.settings for m in other.movement] == [m.settings for m in base.movement]
    usual = _usual_file(tmp_path, base)
    states, _ = _both(tmp_path, run, _inputs(run, _db(2.0)), path, usual, signal_file=tmp_path / "signals.toml")
    assert _of(states, 1, slice(HOLD, None)) == {(NM, 9)}


def test_another_animals_usual_is_refused_and_kept(tmp_path):
    run = _run(seconds=2.0)
    path = _states_file(tmp_path)
    state_set = _set(run, path)
    usual = _usual_file(tmp_path, state_set)
    text = usual.read_text().replace(ANIMAL, "another")
    usual.write_text(text)
    states, errors = _both(tmp_path, run, _inputs(run), path, usual, DAY)
    assert str(usual) in errors and "another" in errors and ANIMAL in errors
    assert _of(states, 1, slice(1, None)) == {(NM, 9)}
    with pytest.raises(statesref.UsualError, match="usual.json.*another"):
        statesref.load_usual(usual, state_set, ANIMAL)
    with pytest.raises(statesref.UsualError, match="usual.json.*another"):
        statesref.save_usual(usual, statesref.Usual(), ANIMAL)
    assert usual.read_text() == text
    assert len(statesref.load_usual(usual, state_set, "another").sessions) == 5


@pytest.mark.parametrize("animal", ["", "a\tb", "x" * 65, "\ud800"])
def test_an_animal_needs_an_id(tmp_path, animal):
    with pytest.raises(statesref.UsualError, match="id"):
        statesref.save_usual(tmp_path / "usual.json", statesref.Usual(), animal)
    assert not (tmp_path / "usual.json").exists()


@pytest.mark.parametrize("text", [
    "{", "", "[]", '{"v":2,"animal":"ANIMAL","sessions":[]}', '{"v":1}', '{"v":1,"sessions":[]}',
    '{"v":1,"animal":"ANIMAL","sessions":[],"more":0}', '{"v":1,"animal":7,"sessions":[]}',
    '{"v":1,"animal":"ANIMAL","sessions":[{"day":"today","sources":{}}]}',
    '{"v":1,"animal":"ANIMAL","sessions":[{"day":"2026-12-24","sources":{"shaking":{"settings":"00","minutes":[]}}}]}',
    '{"v":1,"animal":"ANIMAL","sessions":[{"day":"2026-12-24","sources":{"shaking":{"settings":"%s","minutes":[-1]}}}]}' % ("0" * 64),
    '{"v":1,"animal":"ANIMAL","sessions":[{"day":"2026-12-24","sources":{"shaking":{"settings":"%s","minutes":[NaN]}}}]}' % ("0" * 64),
    '{"v":1,"animal":"ANIMAL","sessions":[{"day":"2026-12-24","sources":{"shaking":{"settings":"%s","minutes":[%s]}}}]}' % ("0" * 64, "9" * 400),
])
def test_a_broken_usual_file_is_kept_and_named(tmp_path, text):
    run = _run(seconds=8.0)
    path = _states_file(tmp_path)
    usual = tmp_path / "usual.json"
    text = text.replace("ANIMAL", ANIMAL)
    usual.write_text(text)
    states, errors = _both(tmp_path, run, _inputs(run), path, usual, DAY)
    assert str(usual) in errors
    assert usual.read_text() == text and not (tmp_path / "usual.json.new").exists()
    assert _of(states, 1, slice(1, TODAY - 1)) == {(NM, 9)} and _of(states, 1, slice(TODAY, None)) == {(OFF, 0)}
    with pytest.raises(statesref.UsualError, match="usual.json"):
        statesref.save_usual(usual, statesref.Usual(), ANIMAL)
    assert usual.read_text() == text


def test_states_never_reach_the_signals(tmp_path):
    run = _run(simrig.Event("move", 1.0, 3.0), simrig.Event("tongue", 2.0, 2.5))
    inputs = _inputs(run, 12.0)
    table = _table(run)
    path = _states_file(tmp_path)
    usual = _usual_file(tmp_path, _set(run, path))
    out = []
    for name, more in (("without", {}), ("with", {"states_file": path, "usual_file": usual, "day": DAY})):
        rp.cpp(tmp_path / name, rp.SIGNALS, table, run.rate_hz, inputs, **more)
        out.append((tmp_path / name / "out.bin").read_bytes())
    assert out[0] == out[1] and len(out[0]) > 0


# ---- The states file ------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("key, old, new", [
    ("drowsy.ratio", "ratio = 0.1 ", "# "),
    ("drowsy.ratio", "ratio = 0.1 ", "ratio = 0.0 "),
    ("drowsy.more", "ratio = 0.1 ", "more = 1\nratio = 0.1 "),
    ("drowsy.lids.0.camera", 'camera = "face_left"', 'camera = "face"'),
    ("drowsy.lids.0.upper", 'upper = "lid_l"', 'upper = "hand_l"'),
    ("drowsy.lids.0.lower", 'lower = "eye_l"', 'lower = "lid_l"'),
    ("drowsy.lids.0.reference", '["eye_l", "eye_r"]', '["eye_l", "eye_l"]'),
    ("drowsy.lids.0.floor", "floor = 0.5", "floor = 1.5"),
    ("restless.hold_s", "[restless]\nhold_s = 60.0", "[restless]\nhold_s = 3601"),
    ("restless.k", "k = 3.0 ", "k = true "),
    ("restless.spread_least", "spread_least = 0.05", "spread_least = 0"),
    ("restless.today_min", "today_min = 10.0", "today_min = 0.5"),
    ("restless.sessions", "sessions = 5 ", "sessions = 5.0 "),
    ("restless.shaking", "shaking = true", "shaking = 1"),
    ("restless.movement", "[[restless.movement]]", "[[restless.moves]]"),
    ("restless.movement.0.name", 'name = "body_left"', 'name = "shaking"'),
    ("restless.movement.1.name", 'name = "body_right"', 'name = "body_left"'),
    ("restless.movement.1.camera", 'camera = "body_right"', 'camera = "body_left"'),
    ("restless.movement.0.keypoints", '"hand_l", ', '"nose", '),
    ("restless.movement.0.window_ms", "window_ms = 100.0", "window_ms = 0.0"),
    ("other", "[drowsy]", "[other]\n[drowsy]"),
])
def test_a_wrong_setting_is_refused_by_name(tmp_path, key, old, new):
    text = EXAMPLE.read_text()
    assert old in text
    path = tmp_path / "states.toml"
    path.write_text(text.replace(old, new))
    run = _run(seconds=0.1)
    with pytest.raises(statesref.StatesError) as python:
        _set(run, path)
    with pytest.raises(rp.Refused) as cpp:
        rp.cpp(tmp_path, rp.SIGNALS, _table(run), run.rate_hz, _inputs(run), states_file=path)
    assert python.value.key == cpp.value.key == key
