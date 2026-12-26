"""Lines and steps (`docs/contracts/page-message.md`, "Lines" and "Steps"): each signal's confidence or level, and the
sets of 50 ms gathered into one page message. Every run goes through C++ (`xspectator_replay --steps`) and the Python
reference (`wl_xspectator.linesref`), which must write the same bytes."""

from __future__ import annotations

import math
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

import signals_replay as rp
from wl_xspectator import linesref, message, pagemsg, signalsref, simrig, simsound

sys.path.insert(0, str(rp.ROOT / "tools"))
import make_page_session  # noqa: E402

RATE = 100.0
ON, OFF, NM = 1, 0, 2
STEP_NS = 50_000_000
RUN = rp.STEPS_RUN
UNHELD = {"on_after_ms": 0.0, "off_after_ms": 0.0}
FACE = {"camera": "face_left", "floor": 0.5, **UNHELD}
BODY = {"camera": "body_left", "floor": 0.5, **UNHELD}
TONGUE = {"kind": "seen", "keypoint": "tongue", **FACE}
HEARD = {"kind": "sound", "feature": "loudness", "above": -30.0, **UNHELD}
LIMBS = ["hand_l", "hand_r", "wrist_l", "wrist_r", "elbow_l", "elbow_r", "shoulder_l", "shoulder_r", "hip_l", "hip_r"]


def _run(*events, seconds=3.0, seed=7, rig=rp.SMALL_RIG) -> simrig.SimRun:
    return simrig.draw(simrig.Script(events), rig, seconds, seed)


def _file(tmp_path: Path, signals: dict) -> Path:
    path = tmp_path / "signals.toml"
    path.write_text(rp.toml_text(rp.SOUND, signals))
    return path


def _offset(run, role: str, name: str) -> int:
    k = run.roles.index(role)
    return sum(len(n) for n in run.names[:k]) + run.names[k].index(name)


HEAD = message.HeadEntry("scan-a@3", "9f3c0a11d2e47b58")


def _head(turn: float, flags: int = 0) -> message.Head:
    return message.Head(0, 0, flags, 1, 6, 0, (1.0, 2.0, 3.0), (0.5, 0.5, 0.5), (0.375, 0.375, 0.375), (0.25, 0.25, 0.25),
                        (turn, -4.0, 0.25), (0.75, 1.5, 2.0), (0.625, 1.0, 1.5), (0.5, 0.25, 1.0))


def _lost(why: int, flags: int = 0) -> message.Head:
    return message.Head(why=why, flags=flags)


def _record(inputs, said, i: int, lab_ns: int, head: message.Head = message.Head()) -> message.Record:
    signals = tuple(message.SignalState(int(s), int(w), int(c))
                    for s, w, c in zip(said.state[i], said.why[i], said.changes[i]))
    mid = int(inputs.start_ns[i]) + (int(inputs.end_ns[i]) - int(inputs.start_ns[i])) // 2
    return message.Record(int(inputs.sets[i]), mid, 0, lab_ns, 0, 0, 0, 15, (0, 0, 0, 0), (), (), signals, (), head)


def _both(tmp_path: Path, path: Path, run, inputs, data=None, lab_ns=None, heads=None, named=message.HeadEntry()):
    """C++'s page messages and the Python reference's, which must be the same bytes: returns the table, the steps, and
    what the judge said of each set. `heads` has each set's head, and `named` is what the table says of the head."""
    table = replace(signalsref.table_of(run, signalsref.signal_names(path)), head=named)
    signal_set = signalsref.load(path, table)
    steps_file = tmp_path / "steps.jsonl"
    said = rp.cpp(tmp_path, path, table, run.rate_hz, inputs, tmp_path / "card.xsdq" if data is not None else None,
                  40.0, steps_file=steps_file, lab_ns=lab_ns, heads=heads, every=rp.signals_rig(run).every)
    judged = rp.python(signal_set, run.rate_hz, inputs, said.features if data is not None else None, said.by_arrival, heads,
                       rp.signals_rig(run))
    rp.assert_same(said, judged)

    page_table = linesref.page_table(signal_set, table, RUN)
    lines = linesref.Lines(signal_set)
    steps = linesref.Steps(signal_set, STEP_NS, table.head)
    expected = [pagemsg.pack_table(page_table)]
    for i in range(len(inputs.sets)):
        row = lines.step(inputs.keypoints[i], inputs.status[i], judged.features[i])
        step = steps.add(_record(inputs, judged, i, 0 if lab_ns is None else int(lab_ns[i]),
                                 *(heads[i:i + 1] if heads else [])), row)
        if step is not None:
            expected.append(pagemsg.pack_step(rp.filled(step, page_table)))
    got = steps_file.read_bytes().splitlines()
    assert len(got) == len(expected), f"C++ wrote {len(got)} messages, Python {len(expected)}"
    for n, (a, b) in enumerate(zip(got, expected)):
        assert a == b, f"message {n} differs"
    messages = [pagemsg.unpack(m) for m in got]
    for step in messages[1:]:
        pagemsg.check_step(step, messages[0])
    return messages[0], messages[1:], judged


def _spread(inputs) -> None:
    """One set a step: set i's exposure is inside step i."""
    inputs.start_ns[:] = inputs.sets.astype(np.int64) * STEP_NS + 1_000_000
    inputs.end_ns[:] = inputs.start_ns + 1_000_000


def test_cpp_and_python_agree_step_by_step(tmp_path):
    """Forty simulated seconds, the fixture's signals (every rule kind) with a nested any and an all of sounds added,
    sounds, gaps, each status and lab time coming and going: the same bytes, the table's too."""
    rng = np.random.default_rng(11)
    events = [simrig.Event("raise_hand", 1.0, 6.0, side="left"), simrig.Event("raise_hand", 3.0, 8.0, side="right"),
              simrig.Event("tongue", 4.0, 4.02), simrig.Event("tongue", 9.0, 11.0), simrig.Event("mouth_open", 10.0, 14.0),
              simrig.Event("move", 15.0, 20.0), simrig.Event("camera_off", 22.0, 23.0, slot=2),
              simrig.Event("mic_off", 25.0, 26.0, channel="MIC"), simrig.Event("shake", 28.0, 30.0)]
    run = _run(*events, seconds=40.0)
    text = rp.SIGNALS.read_text()
    added = """
[signal.nested]
kind = "any"
of = ["licking", "both_hands_up", "voice"]
on_after_ms = 0.0
off_after_ms = 0.0

[signal.both_heard]
kind = "all"
of = ["voice", "loud_noise"]
on_after_ms = 0.0
off_after_ms = 0.0
"""
    path = tmp_path / "signals.toml"
    path.write_text(text + added)
    status = np.stack([np.where(run.present >> s & 1, 0, 1) for s in range(message.SLOTS)], axis=1).astype(np.uint8)
    status[3000:3100, 0] = 3
    status[3200:3300, 3] = 4
    at = np.arange(run.sets)
    status[(at >= 600) & (at < 2600) & (at % 2 > 0), 2:4] = 5  # the body at half rate, a lost stretch among it
    status[(at >= 400) & (at < 1500) & (at % 12 > 0), 0] = 5  # a face camera with steps it is not due in at all
    inputs = rp.inputs_of(run, 0.5, status=status)
    n, k = inputs.keypoints.shape[:2]
    some = rng.random((n, k)) < 0.05
    inputs.keypoints[:, :, 2][some] = rng.choice([0.1, 0.45, 0.5, 0.62, 0.9], some.sum())
    sounds = (simsound.Tone("MIC", 4.0, 4.3, 900.0, 0.1), simsound.Tone("MIC2", 12.0, 13.0, 900.0, 1.0))
    data = rp.write_card(tmp_path, run, sounds)
    lab = 1_766_102_400_000_000_000 + inputs.start_ns
    lab[:700] = 0
    lab[2001:2004] = 0
    table, steps, judged = _both(tmp_path, path, run, inputs, data, lab_ns=lab)

    assert len(steps) == 40 * 20 - 1, "one step each 50 ms but the last"
    assert {s.line for s in table.signals} == {"confidence", "level"} and table.head_still is None
    by_name = {s.name: s.line for s in table.signals}
    assert by_name["nested"] == "confidence" and by_name["both_heard"] == "level" and by_name["licking"] == "confidence"
    assert by_name["face_to_screen"] == "confidence"
    rows = [row for step in steps for row in step.signals]
    assert {0, 1, 2} <= {row.state for row in rows}
    assert {1, 2, 3, 4, 5, 6, 7} <= {row.why for row in rows}
    assert any(row.value is None for row in rows) and any(row.value is not None for row in rows)
    assert any(step.lab_us == 0 for step in steps) and any(step.lab_us > 0 for step in steps)


# A camera that is not due ----------------------------------------------------------------------------------------------

HAND = {"kind": "inside", "keypoint": "hand_l", "polygon": [[0.0, 0.0], [96.0, 0.0], [96.0, 30.0], [0.0, 30.0]], **BODY}
NOSE = {"kind": "seen", "keypoint": "nose", **dict(FACE, floor=0.2)}


def _wavering(tmp_path, rig, folder: str, spread: bool = False, change=None) -> tuple:
    """A hand whose likelihood takes a new value every ten sets, and a nose less likely but farther above its floor."""
    run = _run(simrig.Event("raise_hand", 1.0, 2.0, side="left"), rig=rig)
    signals = {"hand": HAND, "nose": NOSE, "either": {"kind": "any", "of": ["hand", "nose"], **UNHELD}}
    inputs = rp.inputs_of(run)
    seen = np.isfinite(inputs.keypoints[:, _offset(run, "body_left", "hand_l"), 0])
    inputs.keypoints[seen, _offset(run, "body_left", "hand_l"), 2] = (0.6 + 0.001 * (np.arange(run.sets) // 10))[seen]
    inputs.keypoints[:, _offset(run, "face_left", "nose"), 2] = 0.5
    if spread:
        _spread(inputs)
    if change is not None:
        change(inputs)
    (tmp_path / folder).mkdir()
    return _both(tmp_path / folder, _file(tmp_path, signals), run, inputs)


def test_a_camera_not_due_changes_no_step(tmp_path):
    """At half rate the page's steps are those of full rate, the value and threshold an `any` chooses too."""
    _, full, _ = _wavering(tmp_path, rp.SMALL_RIG, "full")
    _, half, _ = _wavering(tmp_path, rp.rig_with({2: 2}), "half")
    assert half == full
    assert {s.signals[2].threshold for s in half} == {0.5}, "the hand is the less sure of the two in every step"


@pytest.mark.parametrize("every", [2, 3])
def test_a_step_its_camera_is_not_due_in_carries_on(tmp_path, every):
    """One set a step: a step with no set the camera was due in shows its last state and line, no gap and no flicker."""
    _, steps, _ = _wavering(tmp_path, rp.rig_with({2: every}), "half", spread=True)
    assert all(row.value is not None and row.state != NM for step in steps for row in step.signals)
    for i, step in enumerate(steps):
        assert step.signals[0] == steps[i - i % every].signals[0] and step.signals[2] == steps[i - i % every].signals[2]
    assert {step.signals[0].state for step in steps} == {ON, OFF}


def test_what_an_earlier_set_said_does_not_count_in_a_step_judged_anew(tmp_path):
    """The hand's camera has no frame in set 104, the last its step is due in. Set 105, in the next step, still says "not
    measured", but that step's own sets measured it."""
    def lose(inputs):
        inputs.status[104, 2] = 1

    _, steps, judged = _wavering(tmp_path, rp.rig_with({2: 2}), "half", change=lose)
    assert judged.why[103:107, 0].tolist() == [0, 1, 1, 0]
    rows = {step.step: step.signals[0] for step in steps}
    assert (rows[20].state, rows[21].state, rows[21].why) == (ON, ON, 0)
    _, steps, judged = _wavering(tmp_path, rp.rig_with({2: 2}), "low", change=lambda inputs: (
        inputs.status.__setitem__((54, 2), 1), inputs.keypoints.__setitem__((slice(50, 54), slice(None), 2), 0.55)))
    row = {step.step: step.signals[0] for step in steps}[11]
    assert (row.state, row.why, row.value) == (OFF, 0, 0.605)


def test_a_kept_line_does_not_count_beside_one_of_the_steps_own(tmp_path):
    """The hand's camera is due on every tenth set, so its line in step 21 is of set 100. The nose's own line in that step
    is the one an `any` of both shows, though the hand's is chosen in some of its sets."""
    run = _run(rig=rp.rig_with({2: 10}))
    signals = {"hand": HAND, "nose": dict(NOSE, floor=0.8), "either": {"kind": "any", "of": ["hand", "nose"], **UNHELD}}
    inputs = rp.inputs_of(run)
    inputs.keypoints[inputs.status[:, 2] == 0, _offset(run, "body_left", "hand_l"), 2] = 0.6
    inputs.keypoints[105, _offset(run, "face_left", "nose"), 2] = 0.82  # else 1.0: farther above its floor than the hand
    _, steps, _ = _both(tmp_path, _file(tmp_path, signals), run, inputs)
    rows = {step.step: step.signals[2] for step in steps}
    assert [(rows[n].value, rows[n].threshold) for n in (20, 21, 23)] == [(0.6, 0.5), (0.82, 0.8), (0.6, 0.5)]


def test_the_mock_up_page_shows_body_cameras_at_half_rate_without_a_flicker(monkeypatch):
    """The mock-up's session has one set a step, so at half rate every second step has no body picture at all: no signal
    and no state is unknown for it, and no line has a hole, that is whole at full rate."""
    full = make_page_session.make()
    load = simrig.load_rig
    monkeypatch.setattr(simrig, "load_rig", lambda path: replace(load(path), slots=tuple(
        replace(s, every=2) if s.role.startswith("body") else s for s in load(path).slots)))
    half = make_page_session.make()
    assert len(half.steps) == len(full.steps) > 3000 and not half.present[1] & 0b01100
    for at, (a, b) in enumerate(zip(full.steps, half.steps)):
        near = full.steps[max(at - 25, 0):at + 25]  # a stretch out may end a set later
        for i, (x, y) in enumerate(zip(a.signals, b.signals)):
            assert y.state != NM or any(s.signals[i].state == NM for s in near), (a.step, i)
            assert y.value is not None or any(s.signals[i].value is None for s in near), (a.step, i)
        for x, y in zip(a.states, b.states):
            assert (y.state == NM) == (x.state == NM), a.step


@pytest.mark.parametrize("share, k", [(0.1, 1), (0.5, 5), (0.55, 6), (1.0, 10)])
def test_present_is_under_its_threshold_exactly_when_its_condition_is_false(tmp_path, share, k):
    run = _run(seconds=2.0)
    path = _file(tmp_path, {"here": {"kind": "present", "keypoints": LIMBS, "share": share, **BODY}})
    inputs = rp.inputs_of(run)
    rng = np.random.default_rng(int(share * 100))
    limbs = [_offset(run, "body_left", name) for name in LIMBS]
    for i in range(run.sets):
        likelihood = rng.choice([0.05, 0.3, 0.4999, 0.5, 0.7, 1.0], len(limbs))
        seen = rng.integers(0, len(limbs) + 1)  # every count of keypoints seen turns up
        likelihood = np.where(np.arange(len(limbs)) < seen, np.maximum(likelihood, 0.5), np.minimum(likelihood, 0.4999))
        inputs.keypoints[i, limbs, 2] = rng.permutation(likelihood)
    _spread(inputs)
    _, steps, _ = _both(tmp_path, path, run, inputs)
    states = set()
    for i, step in enumerate(steps):
        row = step.signals[0]
        likelihood = np.sort(inputs.keypoints[i, limbs, 2])[::-1]
        assert row.threshold == 0.5 and row.value == pytest.approx(float(likelihood[k - 1]), abs=1e-4)
        assert (row.value < row.threshold) == (row.state == OFF), f"set {i}"
        states.add(row.state)
    assert states == {ON, OFF}


def test_a_20_ms_signal_is_on_in_its_step(tmp_path):
    run = _run(simrig.Event("tongue", 1.01, 1.03))
    path = _file(tmp_path, {"tongue": TONGUE})
    inputs = rp.inputs_of(run)
    _, steps, judged = _both(tmp_path, path, run, inputs)
    on_sets = np.flatnonzero(judged.state[:, 0] == ON)
    assert len(on_sets) == 2
    on = [step for step in steps if step.signals[0].state == ON]
    mids = (inputs.start_ns + (inputs.end_ns - inputs.start_ns) // 2) // STEP_NS
    assert [step.step for step in on] == sorted(set(mids[on_sets].tolist())) and len(on) == 1


def test_a_short_lick_shows_its_peak(tmp_path):
    """A level is the step's highest and a confidence its lowest, so a sound shorter than a step keeps its peak."""
    run = _run()
    path = _file(tmp_path, {"heard": HEARD, "tongue": TONGUE})
    data = rp.write_card(tmp_path, run, (simsound.Tone("MIC", 1.012, 1.022, 900.0, 0.3),))
    inputs = rp.inputs_of(run)
    tongue = _offset(run, "face_left", "tongue")
    inputs.keypoints[:, tongue, 2] = 0.9
    inputs.keypoints[101, tongue, 2] = 0.2
    _, steps, judged = _both(tmp_path, path, run, inputs, data)
    mids = (inputs.start_ns + (inputs.end_ns - inputs.start_ns) // 2) // STEP_NS
    loudness = judged.features[:, signalsref.FEATURES.index("loudness")]
    step = next(s for s in steps if s.step == mids[101])
    of_step = loudness[mids == step.step]
    assert np.nanmax(of_step) > -30.0 > np.nanmin(of_step), "the sound is shorter than the step"
    assert step.signals[0].value == pytest.approx(float(np.nanmax(of_step)), abs=1e-4)
    assert step.signals[0].state == ON and step.signals[0].threshold == -30.0
    assert step.signals[1].value == 0.2


def test_a_skipped_step_is_no_data(tmp_path):
    """A step no set fell in is not sent: its number is missing, and a missing number is "no data"."""
    run = _run()
    path = _file(tmp_path, {"tongue": TONGUE})
    inputs = rp.inputs_of(run)
    mids = (inputs.start_ns + (inputs.end_ns - inputs.start_ns) // 2) // STEP_NS
    gone = int(mids[150])
    keep = mids != gone
    for name in ("sets", "start_ns", "end_ns", "status", "keypoints", "features"):
        setattr(inputs, name, getattr(inputs, name)[keep])
    _, steps, _ = _both(tmp_path, path, run, inputs)
    numbers = [s.step for s in steps]
    assert numbers == [int(n) for n in sorted(set(mids.tolist())) if n != gone][:-1]
    after = numbers[numbers.index(gone - 1) + 1]
    assert after == gone + 1, "nothing stands in for the missing step"


def test_a_lost_camera_has_no_confidence_and_says_camera(tmp_path):
    run = _run(seconds=2.0)
    signals = {"hand": {"kind": "seen", "keypoint": "hand_l", **BODY}, "tongue": TONGUE, "heard": HEARD,
               "face": {"kind": "apart", "keypoints": ["eye_l", "eye_r"], "reference": ["nose", "chin"],
                        "ratio": 1.0, **FACE, "camera": "face"},
               "one": {"kind": "any", "of": ["hand", "heard"], **UNHELD},
               "two": {"kind": "all", "of": ["hand", "tongue"], **UNHELD}}
    path = _file(tmp_path, signals)
    data = rp.write_card(tmp_path, run)
    status = np.zeros((run.sets, message.SLOTS), np.uint8)
    status[:, 2] = 2
    _, steps, _ = _both(tmp_path, path, run, rp.inputs_of(run, status=status), data)
    for step in steps:
        hand, _, _, face, one, two = step.signals
        assert (hand.state, hand.why, hand.value, hand.threshold) == (NM, 1, None, 0.5)
        assert (face.why, face.value, face.threshold) == (5, None, 0.5)
        # An any with a confidence member never borrows a sound's level: its line stays a confidence, here unknown.
        assert (one.value, one.threshold) == (None, 0.5)
        # The other member of the all still has a confidence.
        assert two.value == 1.0 or two.value == pytest.approx(0.05)


def test_an_any_takes_the_member_least_above_its_floor(tmp_path):
    """The smallest value - threshold among the members with a confidence, the first in `of` on a tie, an any inside an
    any read through; all sounds: the first one's level."""
    run = _run(seconds=2.0)
    signals = {
        "a": {"kind": "seen", "keypoint": "hand_l", **BODY, "floor": 0.5},
        "b": {"kind": "seen", "keypoint": "hand_r", **BODY, "floor": 0.25},
        "c": {"kind": "seen", "keypoint": "wrist_l", **BODY, "floor": 0.75},
        "s": HEARD, "t": dict(HEARD, above=-10.0),
        "inner": {"kind": "any", "of": ["b", "a"], **UNHELD},
        "outer": {"kind": "all", "of": ["s", "c", "inner"], **UNHELD},
        "sounds": {"kind": "any", "of": ["t", "s"], **UNHELD},
    }
    path = _file(tmp_path, signals)
    inputs = rp.inputs_of(run)
    a, b, c = (_offset(run, "body_left", n) for n in ("hand_l", "hand_r", "wrist_l"))
    inputs.keypoints[:, a, 2], inputs.keypoints[:, b, 2], inputs.keypoints[:, c, 2] = 0.875, 0.625, 1.0
    inputs.keypoints[100:, b, 2] = 1.0  # a: 0.375 above; b: 0.75; c: 0.25
    inputs.features[:] = -20.0
    _spread(inputs)
    table, steps, _ = _both(tmp_path, path, run, inputs)
    early, late = steps[0].signals, steps[150].signals
    # b and a both 0.375 above: the first in `of`, b.
    assert (early[5].value, early[5].threshold) == (0.625, 0.25)
    assert (late[5].value, late[5].threshold) == (0.875, 0.5)
    assert (early[6].value, early[6].threshold) == (1.0, 0.75)
    assert (early[7].value, early[7].threshold) == (-20.0, -10.0)
    assert [s.line for s in table.signals][5:] == ["confidence", "confidence", "level"]


def test_the_table_takes_each_keypoints_highest_floor(tmp_path):
    run = _run(seconds=1.0)
    signals = {
        "low": {"kind": "seen", "keypoint": "eye_l", **FACE, "floor": 0.3},
        "open": {"kind": "apart", "keypoints": ["mouth_top", "mouth_low"], "reference": ["eye_l", "eye_r"],
                 "ratio": 0.3, **FACE, "floor": 0.7},
        "still": {"kind": "moving", "keypoints": ["hip_l"], "reference": ["shoulder_l", "shoulder_r"],
                  "window_ms": 100.0, "speed": 0.3, **BODY, "floor": 0.4},
        "pair": {"kind": "seen", "keypoint": "tongue", **FACE, "camera": "face", "floor": 0.9},
    }
    table, _, _ = _both(tmp_path, _file(tmp_path, signals), run, rp.inputs_of(run))
    floors = {c.role: dict(zip(c.keypoints, c.floors)) for c in table.cameras}
    assert floors["face_left"]["eye_l"] == 0.7 and floors["face_left"]["eye_r"] == 0.7
    assert floors["face_left"]["mouth_top"] == 0.7 and floors["face_left"]["tongue"] is None
    assert floors["body_left"]["hip_l"] == 0.4 and floors["body_left"]["shoulder_r"] == 0.4
    assert floors["body_left"]["hand_l"] is None and set(floors["face_right"].values()) == {None}


def test_lab_time_is_the_first_set_that_knows_it(tmp_path):
    run = _run(seconds=1.0)
    inputs = rp.inputs_of(run)
    inputs.start_ns[:] = inputs.sets.astype(np.int64) * 10_000_000 + 2_000_000
    inputs.end_ns[:] = inputs.start_ns + 2_000_000  # the middle 3 ms into its 10 ms
    base = 1_766_102_400_000_000_000
    lab = np.zeros(run.sets, np.int64)
    lab[7] = base + 73_000_000  # step 1's third set: its middle is 73 ms in rig time
    lab[9] = base + 999_000_000  # a later set of the same step, which says otherwise
    _, steps, _ = _both(tmp_path, _file(tmp_path, {"tongue": TONGUE}), run, inputs, lab_ns=lab)
    assert [s.lab_us for s in steps[:3]] == [0, (base + 50_000_000) // 1000, 0]


def _five_a_step(run) -> rp.Inputs:
    """Set i in step i // 5, however the sets are then put in order."""
    inputs = rp.inputs_of(run)
    inputs.start_ns[:] = inputs.sets.astype(np.int64) * 10_000_000 + 2_000_000
    inputs.end_ns[:] = inputs.start_ns + 2_000_000
    return inputs


def _ordered(inputs, order) -> None:
    for name in ("sets", "start_ns", "end_ns", "status", "keypoints", "features"):
        setattr(inputs, name, getattr(inputs, name)[order])


@pytest.mark.parametrize("seed", [1, 2, 3])
@pytest.mark.parametrize("named", [HEAD, message.HeadEntry(), message.HeadEntry("scan-a@3", ""),
                                   message.HeadEntry("", HEAD.calibration)])
def test_cpp_and_python_agree_on_heads_that_come_and_go(tmp_path, named, seed):
    """Random heads, in sets that come out of their order within a step: the same bytes from both."""
    rng = np.random.default_rng(seed)
    run = _run(seconds=10.0)
    inputs = _five_a_step(run)
    _ordered(inputs, np.concatenate([rng.permutation(5) + k for k in range(0, run.sets, 5)]))
    whys = [int(w) for w in message.Why if w]
    heads = []
    for i in range(run.sets):
        often = (0.0, 0.3, 1.0)[int(inputs.sets[i]) // 5 % 3]  # steps with none, with some and with all measured
        flags = int(rng.integers(2))
        if named == HEAD and rng.random() < often:
            deg, error = rng.normal(0, 40, 3), rng.exponential(1.0, 3) * rng.choice([1e-5, 1.0], 3) + 1e-9
            heads.append(message.Head(0, 0, flags, 3, 7, 1, (1.0, 2.0, 3.0), (0.5, 0.5, 0.5), (0.5, 0.5, 0.5), (0.25, 0.25, 0.25),
                                      *(tuple(map(float, np.float32(v))) for v in (deg, error, error, error * rng.random(3)))))
        else:
            some = whys if inputs.sets[i] // 5 % 2 else [10, 11]
            heads.append(_lost(int(rng.choice(some)) if named == HEAD else int(rng.choice([5, 6])), flags))
    _, steps, _ = _both(tmp_path, _file(tmp_path, {"tongue": TONGUE}), run, inputs, heads=heads, named=named)
    said = [step.head for step in steps]
    if named == message.HeadEntry():
        assert said == [None] * len(steps), "nothing to say of a head that no table names"
    elif named != HEAD:
        assert {h.state for h in said} == {2} and {h.why for h in said} == {5, 6}
    else:
        assert {h.state for h in said} == {0, 2} and {h.provisional for h in said} == {True, False}
        assert {0, 1, 10} <= {h.why for h in said} and all(h.side is None for h in said)


def test_a_step_keeps_the_last_measured_head_of_its_sets(tmp_path):
    """The last by the sets' own numbers, not by when they came; and none is made up where none was measured."""
    run = _run(seconds=1.0)
    inputs = _five_a_step(run)
    heads = [_lost(5)] * run.sets
    heads[0], heads[2], heads[3], heads[4] = _head(10.0), _head(30.0, message.HEAD_PROVISIONAL), _head(20.0), _lost(1)
    heads[5:10] = [_lost(11, 1), _lost(10, 1), _lost(7, 1), _lost(11, 1), _lost(11)]  # the reason of the lowest number
    heads[10:15] = [_lost(11), _lost(11), _lost(11), _lost(10), _lost(11, 1)]
    order = np.arange(run.sets)
    order[[2, 3]] = [3, 2]  # set 3 before set 2
    order[[13, 14]] = [14, 13]
    _ordered(inputs, order)
    _, steps, _ = _both(tmp_path, _file(tmp_path, {"tongue": TONGUE}), run, inputs, heads=[heads[i] for i in order],
                        named=HEAD)
    assert steps[0].head == pagemsg.PageHead(0, 0, (20.0, -4.0, 0.25), (0.75, 1.5, 2.0), (0.5, 0.25, 1.0), False, None)
    assert steps[1].head == pagemsg.PageHead(2, 7, None, None, None, False, None)
    assert steps[2].head == pagemsg.PageHead(2, 10, None, None, None, True, None)
    assert steps[3].head == pagemsg.PageHead(2, 5, None, None, None, False, None), "nothing of the step before"


def test_a_blocked_camera_says_so_in_its_step(tmp_path):
    run = _run(seconds=1.0)
    path = _file(tmp_path, {"hand": {"kind": "seen", "keypoint": "hand_l", **BODY}, "tongue": TONGUE})
    status = np.zeros((run.sets, message.SLOTS), np.uint8)
    status[:, 2] = message.Status.BLOCKED
    _, steps, _ = _both(tmp_path, path, run, rp.inputs_of(run, status=status))
    assert {(s.signals[0].state, s.signals[0].why) for s in steps} == {(NM, pagemsg.Why.BLOCKED)}


def test_a_step_refuses_rows_of_another_length(tmp_path):
    table = signalsref.table_of(_run(seconds=0.1), ("hand", "tongue"))
    path = _file(tmp_path, {"hand": {"kind": "seen", "keypoint": "hand_l", **BODY}, "tongue": TONGUE})
    steps = linesref.Steps(signalsref.load(path, table), STEP_NS, message.HeadEntry())
    record = message.Record(0, 0, 0, 0, 0, 0, 0, 15, (0, 0, 0, 0), (), (), (message.SignalState(0, 0, 0),), ())
    with pytest.raises(ValueError):
        steps.add(record, [linesref.Line(math.nan, 0.5, False)] * 2)
