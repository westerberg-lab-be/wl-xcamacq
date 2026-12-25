"""Named signals (`docs/contracts/signals.md`): each rule on simulated runs, the holds, the reasons, the counts, and the
signal file's refusals. Every run goes through C++ (`xspectator_replay`, tests/cpp/replay.cpp) and the Python judge
(`wl_xspectator.signalsref`), which must say the same of every set (tests/signals_replay.py)."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

import signals_replay as rp
from wl_xspectator import message, signalsref, simrig, simsound
from wl_xspectator.message import SLOTS

ROOT = Path(__file__).resolve().parent.parent
RATE = 100.0
ON, OFF, NM = 1, 0, 2


def _run(*events, seconds=3.0, seed=7, rig=rp.SMALL_RIG) -> simrig.SimRun:
    return simrig.draw(simrig.Script(events), rig, seconds, seed)


def _file(tmp_path: Path, signals: dict, sound=None) -> Path:
    tmp_path.mkdir(exist_ok=True)
    path = tmp_path / "signals.toml"
    path.write_text(rp.toml_text(rp.SOUND if sound is None else sound, signals))
    return path


def _judge(tmp_path, signals: dict, run, sounds=(), noise_px=0.2, status=None, change=None):
    """Both readings of `signals` over `run`, with the card drawn; returns C++'s states (the same as Python's)."""
    path = _file(tmp_path, signals)
    data = rp.write_card(tmp_path, run, sounds)
    inputs = rp.inputs_of(run, noise_px, status=status)
    if change is not None:
        change(inputs)
    said, _, signal_set, table = rp.both(tmp_path, path, run, inputs, data)
    return said, signal_set, table


def _first(states: np.ndarray, value: int, start: int) -> int:
    found = np.flatnonzero(states[start:] == value)
    assert len(found), f"never {value} from set {start}"
    return start + int(found[0])


def _holds(rule) -> tuple[int, int]:
    return signalsref.holds(rule["on_after_ms"], RATE), signalsref.holds(rule["off_after_ms"], RATE)


def _follows(states, onset: int, end: int, k_on: int, k_off: int, early: int = 0, late_end: int = 0) -> None:
    """On within its hold plus 1 set of the onset (or `early` sets before it, for a window that reaches ahead), on
    until the end, off within its hold plus 1 set (plus `late_end`) of the end, and never on outside."""
    assert not (states[: onset - early] == ON).any(), "on before its onset"
    on = _first(states, ON, onset - early)
    assert k_on - early <= on - onset <= k_on + 1, (on, onset, k_on)
    assert (states[on:end] == ON).all(), "not on throughout"
    off = _first(states, OFF, end)
    assert k_off <= off - end <= k_off + 1 + late_end, (off, end, k_off)
    assert not (states[off:] == ON).any(), "on again after its end"


HAND = {"kind": "inside", "camera": "body_left", "keypoint": "hand_l",
        "polygon": [[0.0, 0.0], [96.0, 0.0], [96.0, 30.0], [0.0, 30.0]], "floor": 0.5, "on_after_ms": 30.0,
        "off_after_ms": 50.0}
RIGHT_HAND = dict(HAND, camera="body_right", keypoint="hand_r",
                  polygon=[[96.0, 0.0], [192.0, 0.0], [192.0, 30.0], [96.0, 30.0]])
MOUTH = {"kind": "apart", "camera": "face_left", "keypoints": ["mouth_top", "mouth_low"], "reference": ["eye_l", "eye_r"],
         "ratio": 0.3, "floor": 0.5, "on_after_ms": 20.0, "off_after_ms": 40.0}
TONGUE = {"kind": "seen", "camera": "face_left", "keypoint": "tongue", "floor": 0.5, "on_after_ms": 0.0,
          "off_after_ms": 30.0}
EYES = {"kind": "present", "camera": "face_left", "keypoints": ["eye_l", "eye_r", "nose"], "share": 1.0, "floor": 0.5,
        "on_after_ms": 50.0, "off_after_ms": 30.0}
MOVING = {"kind": "moving", "camera": "body_left",
          "keypoints": ["shoulder_l", "shoulder_r", "elbow_l", "elbow_r", "hip_l", "hip_r", "wrist_l", "wrist_r"],
          "reference": ["shoulder_l", "shoulder_r"], "window_ms": 100.0, "speed": 0.05, "floor": 0.5,
          "on_after_ms": 50.0, "off_after_ms": 150.0}
HEARD = {"kind": "sound", "feature": "band1_left", "above": -40.0, "on_after_ms": 0.0, "off_after_ms": 30.0}
LICK = simsound.Tone("MIC", 1.0, 2.0, 900.0, 0.1)
SOUND_EARLY = 2  # sets: a set's window reaches 10 ms + its exposure past its trigger


@pytest.mark.parametrize("kind", [k for k in signalsref.KINDS if k not in signalsref.HEAD_KINDS])
def test_each_rule_on_a_script(tmp_path, kind):
    """Each kind on a scripted run at 100/s: on within on_after_ms + 1 set of its onset, off within off_after_ms + 1
    set of its end. The onset is set 100 (1.0 s) and the end set 200 (2.0 s)."""
    onset, end = 100, 200
    if kind == "inside":
        rule, run, sounds = HAND, _run(simrig.Event("raise_hand", 1.0, 2.0, side="left")), ()
    elif kind == "apart":
        rule, run, sounds = MOUTH, _run(simrig.Event("mouth_open", 1.0, 2.0)), ()
    elif kind == "seen":
        rule, run, sounds = TONGUE, _run(simrig.Event("tongue", 1.0, 2.0)), ()
    elif kind == "present":  # the eyes hidden by a blink: off for the blink, on outside it
        rule, run, sounds = EYES, _run(simrig.Event("blink", 1.0, 2.0)), ()
    elif kind == "moving":
        rule, run, sounds = MOVING, _run(simrig.Event("move", 1.0, 2.0)), ()
    elif kind == "sound":
        rule, run, sounds = HEARD, _run(), (LICK,)
    elif kind == "any":  # seen for its first half, heard for its second
        rule = {"kind": "any", "of": ["seen", "heard"], "on_after_ms": 0.0, "off_after_ms": 20.0}
        run, sounds = _run(simrig.Event("tongue", 1.0, 1.5)), (simsound.Tone("MIC", 1.5, 2.0, 900.0, 0.1),)
    else:  # all: the left hand up from 0.5 s to 2.5 s, the right from 1.0 s to 2.0 s
        rule = {"kind": "all", "of": ["left", "right"], "on_after_ms": 0.0, "off_after_ms": 0.0}
        run = _run(simrig.Event("raise_hand", 0.5, 2.5, side="left"), simrig.Event("raise_hand", 1.0, 2.0, side="right"))
        sounds = ()
    members = {"any": {"seen": TONGUE, "heard": HEARD},
               "all": {"left": dict(HAND, on_after_ms=0.0, off_after_ms=0.0),
                       "right": dict(RIGHT_HAND, on_after_ms=0.0, off_after_ms=0.0)}}.get(kind, {})
    said, _, _ = _judge(tmp_path, {**members, "rule": rule}, run, sounds, noise_px=0.05 if kind == "moving" else 0.2)
    states = said.state[:, -1]
    k_on, k_off = _holds(rule)
    if kind == "present":
        first_on = _first(states, ON, 0)
        assert first_on == k_on, "a run starts off and holds as after a gap"
        assert (states[first_on:onset] == ON).all()
        off = _first(states, OFF, onset)
        assert k_off <= off - onset <= k_off + 1
        assert (states[off:end] == OFF).all()
        assert k_on <= _first(states, ON, end) - end <= k_on + 1
        return
    # A speed over a window ends a window after the motion does; an `any` ends when its member's own hold does.
    late = signalsref.holds(rule.get("window_ms", 0.0), RATE) + (_holds(HEARD)[1] if kind == "any" else 0)
    _follows(states, onset, end, k_on, k_off, early=SOUND_EARLY if kind in ("sound", "any") else 0, late_end=late)
    # Only a sound window the card has not covered yet, at the run's two ends, is not measured.
    assert not (states[5:-5] == NM).any()
    # So is a speed in the first set, with no picture before it.
    assert kind in ("sound", "any") or np.flatnonzero(states == NM).tolist() == ([0] if kind == "moving" else [])


def test_a_gap_is_never_on_or_off(tmp_path):
    """30 sets below the floor inside an "on": those 30 are not measured, why 7; after them the signal is off, and on
    again only after its on_after_ms."""
    run = _run(simrig.Event("raise_hand", 0.5, 2.5, side="left"))
    hand = sum(len(n) for n in run.names[:2]) + run.names[2].index("hand_l")
    gap = slice(120, 150)

    def low(inputs):
        inputs.keypoints[gap, hand, 2] = 0.1

    said, _, _ = _judge(tmp_path, {"hand": HAND}, run, change=low)
    states, whys = said.state[:, 0], said.why[:, 0]
    k_on, _ = _holds(HAND)
    assert (states[60:120] == ON).all()
    assert (states[gap] == NM).all() and (whys[gap] == 7).all()
    assert (states[150 : 150 + k_on] == OFF).all(), "the hold starts over after a gap"
    assert states[150 + k_on] == ON
    assert (whys[states != NM] == 0).all()


@pytest.mark.parametrize("lost, whys", [
    ({(120, 135): 2}, 1), ({(120, 135): 3}, 2), ({(120, 135): 4}, 3), ({(120, 135): 6}, 10), ({(120, 135): "unlikely"}, 7),
    ({(120, 135): "skipped"}, 1), ({(110, 125): 2, (125, 135): 3}, 2), ({(120, 130): 3, (130, 135): 4}, 2),
], ids=["lost", "lamp", "model", "blocked", "likelihood", "skipped", "only the window's", "the lowest"])
def test_a_speed_with_no_picture_before_it_is_not_measured(tmp_path, lost, whys):
    """The body moves from 1.0 to 2.0 s, and every picture of `moving`'s whole window (100 ms, 10 sets) is lost before set 135.
    Nothing says how fast it moves there: never "off", but not measured, with the reason its pictures were lost for."""
    run, at_once = _run(simrig.Event("move", 1.0, 2.0)), dict(MOVING, on_after_ms=0.0, off_after_ms=0.0)
    status, keep = np.zeros((run.sets, SLOTS), np.uint8), np.ones(run.sets, bool)
    shoulder = sum(len(n) for n in run.names[:2]) + run.names[2].index("shoulder_l")
    for (a, b), what in lost.items():
        if what == "skipped":
            keep[a:b] = False
        elif what != "unlikely":
            status[a:b, 2] = what

    def change(inputs):
        for (a, b), what in lost.items():
            if what == "unlikely":
                inputs.keypoints[a:b, shoulder, 2] = 0.1
        for name in ("sets", "start_ns", "end_ns", "status", "keypoints", "features"):
            setattr(inputs, name, getattr(inputs, name)[keep])

    said, _, _ = _judge(tmp_path, {"moving": at_once}, run, noise_px=0.05, status=status, change=change)
    sets = np.flatnonzero(keep)
    state, why = (dict(zip(sets.tolist(), v[:, 0].tolist())) for v in (said.state, said.why))
    assert (state[135], why[135]) == (NM, whys)
    assert [state[s] for s in range(136, 146)] == [ON] * 10, "from the next picture on it is known again"
    assert (state[0], why[0]) == (NM, 1), "and so is a run's first picture"


def test_a_window_partly_lost_is_judged_by_what_is_left(tmp_path):
    """Nine of the window's ten sets lost: the tenth, 10 sets back, still says how far it went. A body that moves is on at once,
    one that does not is off. (In the next set only one set back is left, and there the noise alone is a speed: `on_after_ms`
    is what keeps that out.)"""
    at_once = dict(MOVING, on_after_ms=0.0, off_after_ms=0.0)
    status = np.zeros((300, SLOTS), np.uint8)
    status[126:135, 2] = 2
    for events, state in (((simrig.Event("move", 1.0, 2.0),), ON), ((), OFF)):
        said, _, _ = _judge(tmp_path / str(state), {"moving": at_once}, _run(*events), noise_px=0.05, status=status)
        assert (said.state[135, 0], said.why[135, 0]) == (state, 0)


@pytest.mark.parametrize("status, why", [(2, 1), (1, 1), (3, 2), (4, 3)])
def test_the_lowest_reason_wins(tmp_path, status, why):
    """A camera lost (or no frame, a wrong lamp, no model) and a low likelihood at once give the camera's reason, never
    the likelihood's 7."""
    run = _run(simrig.Event("raise_hand", 0.5, 2.5, side="left"))
    hand = sum(len(n) for n in run.names[:2]) + run.names[2].index("hand_l")
    states = np.zeros((run.sets, SLOTS), np.uint8)
    states[120:130, 2] = status

    def low(inputs):
        inputs.keypoints[115:135, hand, 2] = 0.1  # the likelihood low around and inside the camera's stretch

    said, _, _ = _judge(tmp_path, {"hand": HAND}, run, status=states, change=low)
    assert (said.why[120:130, 0] == why).all()
    assert (said.why[115:120, 0] == 7).all() and (said.why[130:135, 0] == 7).all()


def test_a_blocked_camera_is_said_as_itself(tmp_path):
    """Reason 10, never the likelihood's 7: a camera not measured gives no keypoint to doubt."""
    run = _run(simrig.Event("raise_hand", 0.5, 2.5, side="left"))
    states = np.zeros((run.sets, SLOTS), np.uint8)
    states[120:130, 2] = 6
    said, _, _ = _judge(tmp_path, {"hand": HAND, "tongue": TONGUE}, run, status=states)  # both languages
    assert (said.state[120:130, 0] == NM).all() and (said.why[120:130, 0] == 10).all()
    assert (said.why[:, 1] == 0).all(), "another camera's signal is judged as before"


# A camera that is not due -------------------------------------------------------------------------------------------------

HALF = rp.rig_with({2: 2, 3: 2})


@pytest.mark.parametrize("start", [1.0, 1.01])
def test_a_camera_not_due_keeps_its_signals(tmp_path, start):
    """Body cameras on every second set: in a set they are due in, their signals are as at full rate, and in the set after
    it they stay so; the holds are as long in ms, not twice as long, and a set between counts as no change."""
    events = (simrig.Event("raise_hand", start, 2.0, side="left"), simrig.Event("move", 2.3, 2.7))
    signals = {"hand": HAND, "moving": MOVING, "tongue": TONGUE}
    full, _, _ = _judge(tmp_path / "full", signals, _run(*events, seconds=3.5), noise_px=0.05)
    run = _run(*events, seconds=3.5, rig=HALF)
    assert run.status[:4, 2].tolist() == [0, 5, 0, 5] and not run.status[:, 0].any()
    half, _, table = _judge(tmp_path / "half", signals, run, noise_px=0.05)
    for what in (half.state, half.why, half.changes):
        assert np.array_equal(what[1::2, :2], what[0:-1:2, :2]), "a set between changed something"
    first = half.why.copy()
    assert first[:2, 1].tolist() == [1, 1], "a speed has no picture before the first"
    first[:2, 1] = 0
    assert not first.any(), "never lost"
    assert half.changes[-1].tolist() == full.changes[-1].tolist() == [2, 2, 0]
    k_on, k_off = _holds(HAND)
    onset = round(start * RATE)
    for states, late in ((full.state[:, 0], 0), (half.state[:, 0], 1)):  # late: up to one set to be seen, one to be said
        on, off = _first(states, ON, 0), _first(states, OFF, onset + k_on + 3)
        assert onset + k_on <= on <= onset + k_on + 2 * late and 200 + k_off <= off <= 200 + k_off + 2 * late, (on, off)
    assert np.array_equal(half.state[:, 2], full.state[:, 2])

    # Each set has a record, with the camera said as not due and nothing skipped: a reader misses none.
    reader = message.Reader()
    ident = message.table_id(table)
    got = reader.accept(rp.table_message(table))
    inputs = rp.inputs_of(run)
    cuts = np.cumsum([0] + [len(n) for n in run.names])
    for s in range(20):
        status = tuple(run.status[s].tolist())
        record = message.Record(
            s, s * 10_000_000, 0, 0, message.UNKNOWN_ERROR, 0, 0, 0b10011 if s % 2 else 0b11111, status,
            tuple(tuple(map(tuple, inputs.keypoints[s, a:b].tolist())) for a, b in zip(cuts, cuts[1:])),
            tuple(((float("nan"),) * 3,) * len(p.points) for p in table.pairs), tuple(message.SignalState(*map(int, v)) for v in
                                            zip(half.state[s], half.why[s], half.changes[s])),
            tuple(map(float, half.features[s])))
        header = message.Header(message.Kind.PULSES, 1, ident, 0)
        got += reader.accept(message.pack_pulses(header, table, [record]))
    assert [r.set for r in got] == list(range(20)) and (reader.lost, sum(r.skipped for r in got)) == (0, 0)


def test_a_due_frame_that_is_missing_still_ends_its_signals(tmp_path):
    """At half rate, a camera off for sets 120 to 129 has no frame in the even ones and is not due in the odd ones: its
    signal is not measured, for the camera, from set 120 until the next frame, and its hold starts over."""
    run = _run(simrig.Event("raise_hand", 0.5, 2.5, side="left"), simrig.Event("camera_off", 1.2, 1.3, slot=2), rig=HALF)
    assert run.status[118:132, 2].tolist() == [0, 5] + [1, 5] * 5 + [0, 5]
    said, _, _ = _judge(tmp_path, {"hand": HAND}, run)
    states = said.state[:, 0]
    assert (states[60:120] == ON).all()
    assert (states[120:130] == NM).all() and (said.why[120:130, 0] == 1).all()
    assert (states[130:134] == OFF).all() and (states[134:200] == ON).all(), "on_after_ms is 3 sets: the next due one"
    assert said.changes[199, 0] == 3


def test_a_signal_of_a_camera_that_gave_nothing_yet_is_not_measured(tmp_path):
    """A run whose first set is one the camera is not due in: nothing is known yet, so it is not "off"."""
    run = _run(simrig.Event("raise_hand", 0.0, 3.0, side="left"))
    status = np.zeros((run.sets, SLOTS), np.uint8)
    status[:4, 2] = 5
    said, _, _ = _judge(tmp_path, {"hand": HAND}, run, status=status)
    assert (said.state[:4, 0] == NM).all() and (said.why[:4, 0] == 1).all() and (said.state[4:7, 0] == OFF).all()


def test_any_and_all_judge_when_one_of_theirs_was_due(tmp_path):
    """A tongue seen at full rate turns an `any` on in a set the hand's camera is not due in; one of two hands keeps."""
    run = _run(simrig.Event("tongue", 1.01, 1.02), simrig.Event("raise_hand", 1.5, 2.0, side="left"), rig=HALF)
    at_once = dict(on_after_ms=0.0, off_after_ms=0.0)
    hand, right = dict(HAND, **at_once), dict(RIGHT_HAND, **at_once)
    said, _, _ = _judge(tmp_path, {"hand": hand, "right": right, "tongue": dict(TONGUE, **at_once),
                                   "either": {"kind": "any", "of": ["hand", "tongue"], **at_once},
                                   "hands": {"kind": "any", "of": ["hand", "right"], "on_after_ms": 0.0,
                                             "off_after_ms": 10.0}}, run)
    assert np.flatnonzero(said.state[:, 3] == ON).tolist() == [101, *range(150, 200)]
    assert np.flatnonzero(said.state[:, 4] == ON).tolist() == list(range(150, 202)), "its hold ends in a set it is judged in"


def test_blocked_is_said_as_blocked(tmp_path):
    """The stereoscope in: the three face cameras are blocked in every set, though their pictures show the face, and each
    signal that needs them is not measured, why 10; body and sound signals are as without it."""
    events = (simrig.Event("raise_hand", 1.0, 2.0, side="left"), simrig.Event("tongue", 0.5, 2.5),
              simrig.Event("camera_off", 2.0, 2.2, slot=0))
    signals = {"tongue": TONGUE, "mouth": MOUTH, "eyes": EYES, "right_eye": dict(TONGUE, camera="face_right", keypoint="eye_r"),
               "front_eye": dict(TONGUE, camera="face_front", keypoint="eye_l"), "hand": HAND, "heard": HEARD,
               "either": {"kind": "all", "of": ["tongue", "heard"], "on_after_ms": 0.0, "off_after_ms": 0.0}}
    without, _, _ = _judge(tmp_path / "out", signals, _run(*events), (LICK,))
    run = _run(*events, rig=rp.rig_with(stereoscope=True))
    assert (run.status[:, [0, 1, 4]] == 6).all() and not run.status[:, 2:4].any()
    assert run.image(1, 0) is not None and run.record(4, 0) is not None, "its pictures are still taken"
    said, _, _ = _judge(tmp_path / "in", signals, run, (LICK,))
    assert (said.state[:, :5] == NM).all() and (said.why[:, :5] == 10).all() and not said.changes[:, :5].any()
    for what in ("state", "why", "changes"):
        assert np.array_equal(getattr(said, what)[:, 5:7], getattr(without, what)[:, 5:7]), what
    assert (said.state[:, 5] == ON).any() and (said.state[:, 6] == ON).any()
    # The lowest reason, as before: a sound not measured (4) comes before a face blocked (10).
    assert said.state[0, 6] == NM and said.why[0, 7] == 4 and said.why[150, 7] == 10


def test_every_change_is_counted(tmp_path):
    """Each onset and each end adds one, a one-set "on" included; the count is odd exactly while on."""
    run = _run(simrig.Event("tongue", 0.5, 0.8), simrig.Event("tongue", 1.0, 1.01), simrig.Event("tongue", 1.5, 2.0))
    rule = dict(TONGUE, off_after_ms=0.0)
    said, _, _ = _judge(tmp_path, {"tongue": rule}, run)
    states, changes = said.state[:, 0], said.changes[:, 0].astype(int)
    assert (states[100:101] == ON).all() and states[99] == OFF and states[101] == OFF  # the one-set "on"
    stretches = np.count_nonzero(np.diff(np.r_[0, states == ON].astype(int)) == 1)
    assert stretches == 3
    assert changes[-1] == 2 * stretches
    assert ((changes % 2 == 1) == (states == ON)).all()
    moved = np.flatnonzero(np.diff(np.r_[0, changes]))
    flipped = np.flatnonzero(np.diff(np.r_[0, (states == ON).astype(int)]))
    assert np.array_equal(moved, flipped), "a change is counted in the set it happens"


def test_an_end_by_a_gap_is_counted(tmp_path):
    """An "on" that becomes "not measured" has ended: one change, and the onset after the gap another."""
    run = _run(simrig.Event("raise_hand", 0.5, 2.5, side="left"))
    states = np.zeros((run.sets, SLOTS), np.uint8)
    states[120:130, 2] = 2
    said, _, _ = _judge(tmp_path, {"hand": dict(HAND, on_after_ms=0.0)}, run, status=states)
    changes = said.changes[:, 0]
    assert changes[119] == 1 and changes[120] == 2 and changes[130] == 3


def _ten_minute_script(rng) -> tuple[list, list]:
    events, sounds = [], []
    for start in np.arange(1.0, 600.0, 4.0):
        kind = rng.choice(["raise_hand", "mouth_open", "tongue", "move", "camera_off", "lamp_dim", "mic_off", "shake",
                           "blink", "sound"])
        length = float(rng.choice([0.01, 0.05, 0.2, 0.7, 1.5, 2.5]))
        end = float(start + length)
        if kind == "raise_hand":
            events.append(simrig.Event(kind, float(start), end, side=str(rng.choice(["left", "right"]))))
        elif kind in ("camera_off", "lamp_dim"):
            events.append(simrig.Event(kind, float(start), end, slot=int(rng.integers(SLOTS))))
        elif kind == "mic_off":
            events.append(simrig.Event(kind, float(start), end, channel=str(rng.choice(["MIC", "MIC2"]))))
        elif kind == "sound":
            channel = str(rng.choice(["MIC", "MIC2"]))
            sounds.append(simsound.Tone(channel, float(start), end, float(rng.choice([150.0, 900.0, 1800.0])),
                                        float(rng.choice([0.01, 0.1, 1.0]))))
            if rng.random() < 0.3:
                sounds.append(simsound.Burst(channel, float(start), float(start) + 0.005, -9.0))
        else:
            events.append(simrig.Event(kind, float(start), end))
    return events, sounds


def test_cpp_and_python_agree_on_every_record(tmp_path):
    """Ten simulated minutes at 100/s, every event of the script, sounds, gaps and each status: C++ and the Python judge
    give identical states, reasons and counts for every set and every fixture signal."""
    rng = np.random.default_rng(2026)
    events, sounds = _ten_minute_script(rng)
    run = simrig.draw(simrig.Script(events), rp.SMALL_RIG, 600.0, 5)
    status = np.stack([np.where(run.present >> s & 1, 0, 1) for s in range(SLOTS)], axis=1).astype(np.uint8)
    for s in range(SLOTS):
        status[run.states[f"lamp_dim_{s}"] & (status[:, s] == 0), s] = 3  # what the lamp check will say
    status[30_000:30_500, 1] = 2  # a camera lost
    status[40_000:40_300, 3] = 4  # no model
    odd = np.arange(run.sets) % 2 == 1
    status[odd & (np.arange(run.sets) >= 41_000) & (np.arange(run.sets) < 50_000), 2:4] = 5  # the body at half rate
    status[np.arange(run.sets) % 7 > 0, 1] = 5  # a face camera on each seventh set
    status[42_000:42_300, 0] = 6  # blocked

    def gaps(inputs):
        n, k = inputs.keypoints.shape[:2]
        low = rng.random((n, k)) < 0.01
        inputs.keypoints[:, :, 2][low & (inputs.keypoints[:, :, 2] > 0)] = 0.1

    data = rp.write_card(tmp_path, run, sounds)
    inputs = rp.inputs_of(run, 0.5, status=status)
    gaps(inputs)
    said, judged, signal_set, _ = rp.both(tmp_path, rp.SIGNALS, run, inputs, data)
    assert said.state.shape == (60_000, len(signal_set.rules))
    # Not a vacuous agreement: every state and every reason occurred, and things changed.
    assert {ON, OFF, NM} <= set(np.unique(said.state))
    assert set(range(1, 8)) <= set(np.unique(said.why))
    assert (said.changes[-1] > 10).sum() >= 8


def test_a_signal_file_missing_a_setting_is_refused_by_name(tmp_path):
    """Every key the fixture holds, taken out in turn, is refused naming `signal.<name>.<key>` or `sound.<key>`, by
    both readings alike."""
    table = message.unpack(rp.FIXTURES.joinpath("signals", "table.bin").read_bytes(), {}).table
    text = rp.SIGNALS.read_text()
    tried = 0
    for section, keys in _sections(text):
        for key in keys:
            if key.startswith("band"):
                continue
            path = tmp_path / "signals.toml"
            path.write_text(_without(text, section, key))
            with pytest.raises(signalsref.SignalsError) as python:
                signalsref.load(path, table)
            with pytest.raises(rp.Refused) as cpp:
                rp.cpp(tmp_path / "cpp", path, table, RATE, _no_sets(table))
            assert python.value.key == cpp.value.key == f"{section}.{key}"
            tried += 1
    assert tried > 100


@pytest.mark.parametrize("section, key, value, named", [
    ("signal.hand_up_left", "floor", "1.5", "signal.hand_up_left.floor"),
    ("signal.hand_up_left", "floor", "true", "signal.hand_up_left.floor"),
    ("signal.hand_up_left", "kind", '"near"', "signal.hand_up_left.kind"),
    ("signal.hand_up_left", "camera", '"tail_cam"', "signal.hand_up_left.camera"),
    ("signal.hand_up_left", "keypoint", '"tongue"', "signal.hand_up_left.keypoint"),
    ("signal.hand_up_left", "polygon", "[[0, 0], [1, 1]]", "signal.hand_up_left.polygon"),
    ("signal.hand_up_left", "gain", "2", "signal.hand_up_left.gain"),
    ("signal.mouth_open", "keypoints", '["mouth_top"]', "signal.mouth_open.keypoints"),
    ("signal.mouth_open", "reference", '["eye_l", "eye_l"]', "signal.mouth_open.reference"),
    ("signal.present", "share", "0", "signal.present.share"),
    ("signal.moving", "window_ms", "0", "signal.moving.window_ms"),
    ("signal.moving", "speed", "-1", "signal.moving.speed"),
    ("signal.voice", "feature", '"pitch"', "signal.voice.feature"),
    ("signal.voice", "on_after_ms", "-5", "signal.voice.on_after_ms"),
    ("signal.licking", "of", '["licking"]', "signal.licking.of"),
    ("signal.licking", "of", '["tongue_seen", "tongue_seen"]', "signal.licking.of"),
    ("sound", "window_ms", "-1", "sound.window_ms"),
    ("sound", "band1_high_hz", "200.0", "sound.band1_high_hz"),
    ("sound", "colour", "3", "sound.colour"),
])
def test_a_wrong_setting_is_refused_by_name(tmp_path, section, key, value, named):
    table = message.unpack(rp.FIXTURES.joinpath("signals", "table.bin").read_bytes(), {}).table
    path = tmp_path / "signals.toml"
    path.write_text(_with(rp.SIGNALS.read_text(), section, key, value))
    _refused_alike(tmp_path, path, table, named)


def test_a_circle_and_a_missing_or_extra_signal_are_refused_by_name(tmp_path):
    table = message.unpack(rp.FIXTURES.joinpath("signals", "table.bin").read_bytes(), {}).table
    text = rp.SIGNALS.read_text()
    cases = {
        "circle": (_with(_with(text, "signal.licking", "of", '["both_hands_up"]'), "signal.both_hands_up", "of",
                         '["licking"]'), "signal.licking.of"),
        "extra": (text + '\n[signal.tail_up]\nkind = "seen"\n', "signal.tail_up"),
        "missing": (text.replace("[signal.voice]", "[signal.not_voice]"), "signal.voice"),
        "top": (text + "\n[colors]\nnavy = 1\n", "colors"),
        "one edge": (_without(text, "sound", "band1_high_hz"), "sound.band1_high_hz"),
    }
    for name, (body, named) in cases.items():
        path = tmp_path / f"{name.replace(' ', '_')}.toml"
        path.write_text(body)
        _refused_alike(tmp_path, path, table, named)
    path = tmp_path / "no_band.toml"
    path.write_text(_without(_without(text, "sound", "band1_high_hz"), "sound", "band1_low_hz"))
    assert signalsref.load(path, table).sound.band1 is None


def test_an_unset_band_is_not_measured_not_set(tmp_path):
    """The fixture sets no band 2: its features are NaN in every set and a signal on one says "not set" (6), always;
    a signal on band 1 is measured, and "sound input" (4) when its mic is out, never 6."""
    run = _run(simrig.Event("mic_off", 1.0, 1.5, channel="MIC"), seconds=2.0)
    data = rp.write_card(tmp_path, run, (LICK,))
    said, _, signal_set, table = rp.both(tmp_path, rp.SIGNALS, run, rp.inputs_of(run), data)
    feature = list(table.sound)
    assert np.isnan(said.features[:, feature.index("band2_left")]).all()
    assert np.isnan(said.features[:, feature.index("band2_right")]).all()
    names = list(table.signals)
    chewing, licking = names.index("chewing_heard"), names.index("lick_heard")
    assert (said.state[:, chewing] == NM).all() and (said.why[:, chewing] == 6).all()
    assert set(np.unique(said.why[:, licking])) == {0, 4}
    covered = ~np.isnan(said.features[:, feature.index("band1_right")])
    assert (said.why[covered & (said.state[:, licking] == NM), licking] == 4).all()


def test_the_fixture_loads_and_reads_its_pair_as_not_calibrated(tmp_path):
    """The fixture's signals in its own order; `face_to_screen` reads the face pair's 3D points, so it is "not
    calibrated" (5) in every set: there is no stereo in this plan."""
    run = _run(seconds=0.5)
    said, _, signal_set, table = rp.both(tmp_path, rp.SIGNALS, run, rp.inputs_of(run), rp.write_card(tmp_path, run))
    assert [r.name for r in signal_set.rules] == list(signalsref.signal_names(rp.SIGNALS))
    screen = list(table.signals).index("face_to_screen")
    assert (said.why[:, screen] == 5).all()
    order = signal_set.order
    for i, r in enumerate(order):
        assert all(order.index(o) < i for o in signal_set.rules[r].of)


def test_the_fixture_table_is_the_simulated_rigs():
    """tests/fixtures/signals/table.bin, which C++ reads, is what tools/make_signals_fixture.py makes now."""
    done = subprocess.run([sys.executable, str(ROOT / "tools" / "make_signals_fixture.py"), "--check"],
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr


def test_the_contract_lists_every_kind_and_key():
    """The contract's table of kinds is the readers' own (`signalsref.KINDS`, `KEYS`), and its `[sound]` table names
    every sound key."""
    text = (ROOT / "docs" / "contracts" / "signals.md").read_text()
    rows = dict(re.findall(r"^\| `(\w+)` \| [^|]+ \| ((?:`\w+`(?:, )?)+) \|$", text, re.M))
    assert {k: tuple(re.findall(r"`(\w+)`", v)) for k, v in rows.items()} == signalsref.KEYS
    for key in signalsref.SOUND_KEYS + signalsref.BAND_KEYS:
        assert f"`{key}`" in text, key


def test_a_rate_that_is_not_above_zero_is_refused():
    table = message.unpack(rp.FIXTURES.joinpath("signals", "table.bin").read_bytes(), {}).table
    with pytest.raises(ValueError):
        signalsref.Signals(signalsref.load(rp.SIGNALS, table), 0, rp.EACH_SET)


# ---- Helpers --------------------------------------------------------------------------------------------------------


def _no_sets(table) -> rp.Inputs:
    k = sum(len(c.keypoints) for c in table.cameras)
    return rp.Inputs(np.zeros(0, np.uint64), np.zeros(0, np.int64), np.zeros(0, np.int64), np.zeros((0, SLOTS), np.uint8),
                     np.zeros((0, k, 3), np.float32), np.zeros((0, len(table.sound)), np.float32))


def _refused_alike(tmp_path, path, table, named):
    with pytest.raises(signalsref.SignalsError) as python:
        signalsref.load(path, table)
    with pytest.raises(rp.Refused) as cpp:
        rp.cpp(tmp_path / "cpp", path, table, RATE, _no_sets(table))
    assert python.value.key == named
    assert cpp.value.key == named


def _sections(text: str) -> list[tuple[str, list[str]]]:
    out: list[tuple[str, list[str]]] = []
    for line in text.splitlines():
        if line.startswith("["):
            out.append((line[1 : line.index("]")], []))
        elif out and line[:1].isalpha():
            out[-1][1].append(line.split(" ")[0])
    return out


def _without(text: str, section: str, key: str) -> str:
    """`text` with `key` taken out of `[section]`, a list running on over lines included."""
    out, current, open_ = [], None, 0
    for line in text.splitlines():
        if open_ > 0:
            open_ += line.count("[") - line.count("]")
            continue
        if line.startswith("["):
            current = line[1 : line.index("]")]
        if current == section and line.startswith(key + " ="):
            open_ = line.count("[") - line.count("]")
            continue
        out.append(line)
    return "\n".join(out) + "\n"


def _with(text: str, section: str, key: str, value: str) -> str:
    text = _without(text, section, key)
    head = f"[{section}]\n"
    at = text.index(head) + len(head)
    return text[:at] + f"{key} = {value}\n" + text[at:]

