"""Looking away (docs/contracts/states.md): the state judged from the head's signals, in C++ (`xspectator_replay --states`) and
in the Python reference, which must send the same bytes for every set. The heads are scripted or random (simulated); each
set is one 50 ms step, so each set's state is seen."""

from __future__ import annotations

import math
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

import head_replay as hr
import signals_replay as rp
from test_head_signals import NM, OFF, ON, ONE, RATE, RIG, SIGNALS, Script, head, inputs_of, none, script, the_table
from wl_xspectator import linesref, message, pagemsg, signalsref, statesref
from wl_xspectator.message import Why

STATES = rp.FIXTURES / "states" / "head.toml"
HOLD = 100  # sets: the fixture's hold_s at 100 a second
STEP_NS = 50_000_000
LAB = 1_766_102_400_000_000_000


def both(tmp_path: Path, s: Script, states_file: Path = STATES, signal_file: Path = SIGNALS, every=ONE, calibrated=True,
         lab=None) -> list[pagemsg.PageState]:
    """What both say of looking away after each set but the last."""
    table = the_table(signalsref.signal_names(signal_file))
    rig = replace(RIG, every=every)
    if not calibrated:
        table, rig = replace(table, head=message.HeadEntry()), replace(rp.EACH_SET, every=every)
    inputs = inputs_of(s)
    inputs.start_ns[:] = s.sets * STEP_NS + 1_000_000
    inputs.end_ns[:] = inputs.start_ns + 1_000_000
    lab = LAB + inputs.start_ns if lab is None else lab
    rp.cpp(tmp_path, signal_file, table, RATE, inputs, steps_file=tmp_path / "steps.jsonl", lab_ns=lab,
           states_file=states_file, heads=s.heads, every=every, more=hr.head_files(tmp_path) if calibrated else ())
    signal_set = signalsref.load(signal_file, table)
    signals, lines = signalsref.Signals(signal_set, RATE, rig), linesref.Lines(signal_set)
    steps = linesref.Steps(signal_set, STEP_NS, table.head)
    states = statesref.States(statesref.load_states(states_file, table, signal_set), statesref.Usual(), RATE, rig)
    page = linesref.page_table(signal_set, table, rp.STEPS_RUN)
    cuts = np.cumsum([0] + [len(c.keypoints) for c in table.cameras])
    expected = [pagemsg.pack_table(page)]
    for i, number in enumerate(s.sets.tolist()):
        said = signals.step(number, s.points[i], s.status[i], s.heads[i], ())
        record = message.Record(number, int(inputs.start_ns[i]) + 500_000, 0, int(lab[i]), 0, 0, 0, 31, tuple(s.status[i]),
                                tuple(s.points[i, a:b] for a, b in zip(cuts, cuts[1:])), (), tuple(said), (), s.heads[i])
        done = steps.add(record, lines.step(s.points[i], s.status[i], ()))
        if done is not None:
            expected.append(pagemsg.pack_step(rp.filled(done, page, states.now())))
        states.step(record)
    got = (tmp_path / "steps.jsonl").read_bytes().splitlines()
    assert len(got) == len(expected)
    for n, (a, b) in enumerate(zip(got, expected)):
        assert a == b, f"message {n}: C++ {pagemsg.unpack(a).states} against {pagemsg.unpack(b).states}"
    return [pagemsg.unpack(m).states[2] for m in got[1:]]


def of(states, sets=slice(None)) -> set:
    return {(s.state, s.why) for s in states[sets]}


def sources(states, sets=slice(None)) -> set:
    return {tuple(s.source for s in state.sources) for state in states[sets]}


def out(states, sets=slice(None)) -> set:
    return {tuple((o.source, o.why) for o in state.out) for state in states[sets]}


AHEAD, ASIDE = head(), head(turn=45.0)  # 45 degrees: past the whole screen, not yet turned away


def test_it_begins_after_its_hold_and_ends_when_the_head_faces_the_screen(tmp_path):
    s = script([AHEAD] * 50 + [ASIDE] * 200 + [AHEAD] * 50)
    states = both(tmp_path, s)
    assert of(states, slice(0, 50 + HOLD)) == {(OFF, 0)} == of(states, slice(250, None))
    assert of(states, slice(50 + HOLD, 250)) == {(ON, 0)}
    assert sources(states, slice(50 + HOLD, 250)) == {("facing_screen",)} and out(states) == {()}
    began = (LAB + (50 + HOLD) * STEP_NS + 1_000_000) // 1000
    assert {state.since_lab_us for state in states[50 + HOLD:250]} == {began}
    assert {(o.usual, o.today_from_us) for o in states} == {((), None)}
    assert {(p.against, p.factor) for state in states for p in state.sources} == {(None, None)}


def test_looking_at_another_part_of_the_screen_is_not_looking_away(tmp_path):
    s = script([head(turn=t) for t in np.linspace(-27, 27, 250)])
    assert of(both(tmp_path, s)) == {(OFF, 0)}


def test_a_glance_back_starts_the_hold_over(tmp_path):
    s = script(([ASIDE] * 90 + [AHEAD]) * 4)
    assert of(both(tmp_path, s)) == {(OFF, 0)}


def test_a_head_turned_away_and_lost_still_looks_away(tmp_path):
    """It begins while the head is seen, and goes on by the side it was turned to, though facing is no longer known."""
    heads = [AHEAD] * 10 + [head(turn=80.0)] * 80 + [none()] * 40 + [none()] * 40
    s = script(heads, seen=[0.0] * 10 + [80.0] * 80 + [120.0] * 40 + [None] * 40)
    states = both(tmp_path, s)
    assert of(states, slice(0, 110)) == {(OFF, 0)} and of(states, slice(110, 130)) == {(ON, 0)}
    assert sources(states, slice(110, 130)) == {("turned_left",)}
    assert out(states, slice(110, 130)) == {(("facing_screen", 7),)}
    # Then the chair may be empty: neither is known.
    assert of(states, slice(130, None)) == {(NM, 7)}
    assert out(states, slice(130, None)) == {(("facing_screen", 7), ("turned_left", 7), ("turned_right", 7))}


def test_a_side_camera_without_a_picture_is_no_sign_of_a_turned_head(tmp_path):
    """The head was turned to its left and is lost while the right camera gives no picture: it may have turned back."""
    heads = [AHEAD] * 10 + [head(turn=80.0)] * 80 + [none()] * 40
    for status, why, turned in ((2, 1, 1), (3, 2, 2), (6, 7, 10), (5, 7, 7)):
        s = script(heads, seen=[0.0] * 10 + [80.0] * 80 + [120.0] * 40)
        s.status[90:, 1] = status
        states = both(tmp_path, s)
        assert of(states, slice(90, None)) == {(NM, why)}, "the lowest of facing's (7) and the camera's"
        assert out(states, slice(90, None)) == {(("facing_screen", 7), ("turned_left", turned), ("turned_right", turned))}


def test_a_head_known_too_roughly_is_not_called_facing(tmp_path):
    """Not turned, but where its line meets the screen is not known: not measured, never "off"."""
    s = script([head(deg_error=3.95, mm_error=0.0)] * 20 + [head(deg_error=2.9, mm_error=30.0, turn=20.0)] * 20)
    states = both(tmp_path, s)
    assert of(states, slice(20, None)) == {(NM, 11)}
    assert out(states, slice(20, None)) == {(("facing_screen", 11),)}


def test_a_short_gap_keeps_it_and_one_longer_than_the_hold_does_not(tmp_path):
    seen = [45.0] * 600
    heads = [ASIDE] * 600
    heads[200:220] = [none(Why.CAMERA)] * 20
    heads[300:300 + HOLD + 1] = [none(Why.CAMERA)] * (HOLD + 1)
    s = script(heads, seen=seen)
    s.points[:, :, 2] = 0.0  # no point is steady: nothing says it is there
    states = both(tmp_path, s)
    assert of(states, slice(HOLD, 200)) == {(ON, 0)} and of(states, slice(200, 220)) == {(NM, 1)}
    assert of(states, slice(220, 300)) == {(ON, 0)} and states[250].since_lab_us == states[150].since_lab_us
    back = 300 + HOLD + 1
    assert of(states, slice(back, back + HOLD)) == {(OFF, 0)}, "after more than a hold unseen it is judged anew"
    assert of(states, slice(back + HOLD, None)) == {(ON, 0)}


def test_two_glimpses_are_not_looking_away(tmp_path):
    heads = [ASIDE if k % 60 < 5 else none() for k in range(400)]
    s = script(heads, seen=[None] * 400)
    assert of(both(tmp_path, s)) == {(OFF, 0), (NM, 7)}


def test_a_blocked_face_says_so(tmp_path):
    s = script([none(Why.BLOCKED)] * 20, seen=[None] * 20, status=np.array([[6, 6, 5, 5, 6]] * 20, np.uint8))
    assert of(both(tmp_path, s), slice(1, None)) == {(NM, 10)}


@pytest.mark.parametrize("came", [True, False])
def test_it_is_the_same_with_face_cameras_not_due(tmp_path, came):
    """Every face camera on each third set, and of those one in three lost: two thirds of the due sets are measured, whether
    or not the sets between came. With two in three lost there is no evidence for half of them."""
    for lost, then in ((1, ON), (2, OFF)):
        heads = [none(Why.CAMERA) if k % 3 or k // 3 % 3 < lost else ASIDE for k in range(600)]
        s = script(heads, seen=[None] * 600)
        s.status[:, [0, 1, 4]] = np.where(np.arange(600)[:, None] % 3 > 0, 5, 0)
        if not came:
            s = s.without(np.arange(600) % 3 > 0)
        states = both(tmp_path, s, every=(3, 3, 1, 1, 3))
        assert of(states, slice(-60, None)) == {(then, 0), (NM, 1)}, lost


def test_without_its_table_or_a_calibration_it_says_so(tmp_path):
    s = script([none(Why.NOT_CALIBRATED)] * 5, seen=[0.0] * 5)
    assert of(both(tmp_path, s, calibrated=False), slice(1, None)) == {(NM, 5)}
    path = tmp_path / "states.toml"
    path.write_text(STATES.read_text().split("[looking_away]")[0])
    states = both(tmp_path, script([ASIDE] * 5), path)
    assert of(states) == {(NM, 6)} and out(states) == {()}


def test_random_heads_are_judged_alike(tmp_path):
    rng = np.random.default_rng(4)
    n = 6000
    turn = np.repeat(rng.choice([0.0, 20.0, 45.0, 80.0, -80.0, 120.0], n // 40), 40)
    lost = (np.abs(turn) > 100) | (rng.random(n) < 0.1)
    lost |= np.repeat(rng.random(n // 150) < 0.1, 150)
    heads = [none(rng.choice([1, 7])) if gone else head(turn=t, deg_error=e)
             for gone, t, e in zip(lost, turn, rng.choice([0.8, 5.0], n, p=[0.9, 0.1]))]
    s = script(heads, seen=[None if gone and rng.random() < 0.05 else t for gone, t in zip(lost, turn)])
    s.status[np.arange(n) % 2 > 0] = 5
    s.points[1::2] = (math.nan, math.nan, 0)
    s.status[3000:3150] = 6
    s = s.without(rng.random(n) < 0.05)
    lab = LAB + s.sets * STEP_NS
    lab[rng.random(len(lab)) < 0.2] = 0
    states = both(tmp_path, s, every=(2, 2, 2, 2, 2), lab=lab)
    assert of(states) >= {(ON, 0), (OFF, 0), (NM, 1), (NM, 7), (NM, 10), (NM, 11)}
    assert sources(states) >= {("facing_screen",), ("turned_left",), ("facing_screen", "turned_right")}


@pytest.mark.parametrize("change, key", [
    (("hold_s = 1.0\nfacing", "facing"), "looking_away.hold_s"), (('facing = "facing_screen"\n', ""), "looking_away.facing"),
    (('turned = ["turned_left", "turned_right"]\n', ""), "looking_away.turned"),
    (("hold_s = 1.0\nfacing", "hold_s = 0\nfacing"), "looking_away.hold_s"),
    (("hold_s = 1.0\nfacing", "hold_s = 3601\nfacing"), "looking_away.hold_s"),
    (("hold_s = 1.0\nfacing", "hold_s = 1.0\ngaze = 1\nfacing"), "looking_away.gaze"),
    (('"facing_screen"', '"still"'), "looking_away.facing"), (('"facing_screen"', '"nothing"'), "looking_away.facing"),
    (('"facing_screen"', "3"), "looking_away.facing"),
    (('"facing_screen"', '"facing_target"'), "looking_away.facing"),  # less than the whole screen
    (('"turned_left", ', ""), "looking_away.turned"), (('"turned_left"', '"turned_right"'), "looking_away.turned"),
    (('"turned_left"', '"turning"'), "looking_away.turned"), (('["turned_left", "turned_right"]', '"turned_left"'), "looking_away.turned"),
])
def test_a_setting_missing_or_wrong_is_refused_by_name(tmp_path, change, key):
    text = STATES.read_text()
    assert change[0] in text
    path = tmp_path / "states.toml"
    path.write_text(text.replace(*change))
    table = the_table()
    s = script([AHEAD])
    with pytest.raises(rp.Refused) as cpp:
        rp.cpp(tmp_path, SIGNALS, table, RATE, inputs_of(s), heads=s.heads, states_file=path, more=hr.head_files(tmp_path))
    with pytest.raises(statesref.StatesError) as python:
        signal_set = signalsref.load(SIGNALS, table)
        statesref.States(statesref.load_states(path, table, signal_set), statesref.Usual(), RATE, RIG)
    assert cpp.value.key == python.value.key == key


@pytest.mark.parametrize("middle, covers", [
    ([], True), ([[0.0, 160.0]], False), ([[0.0, -100.0]], False),  # a wedge from above, to near the top edge and beyond the middle
    ([[0.0, 170.0]], True), ([[0.0, 164.0]], True),
    ([[5.0, 189.0], [5.0, -170.0], [-5.0, -170.0], [-5.0, 189.0]], False),  # a slit right across: no corner of it on the screen
])
def test_an_area_that_misses_the_middle_does_not_cover_the_screen(tmp_path, middle, covers):
    """The screen's four corners lie in each of these areas."""
    whole = "[[-320.0, -190.0], [320.0, -190.0], [320.0, 190.0], [-320.0, 190.0]]"
    path = tmp_path / "signals.toml"
    path.write_text(SIGNALS.read_text().replace(whole, repr([[-320.0, -190.0], [320.0, -190.0], [320.0, 190.0], *middle,
                                                             [-320.0, 190.0]])))
    s = script([AHEAD])
    state_set = statesref.load_states(STATES, the_table(), signalsref.load(path, the_table()))
    if covers:
        both(tmp_path, s, signal_file=path)
        return
    with pytest.raises(statesref.StatesError, match="does not cover the whole screen"):
        statesref.States(state_set, statesref.Usual(), RATE, RIG)
    with pytest.raises(rp.Refused):
        rp.cpp(tmp_path, path, the_table(), RATE, inputs_of(s), heads=s.heads, states_file=STATES, more=hr.head_files(tmp_path))


def test_an_area_may_miss_the_screens_edge_by_what_the_calibration_allows(tmp_path):
    """The screen is 597.6 x 336.2 mm. Each edge of the area alone too near to the middle is enough to refuse it."""
    whole = "[[-320.0, -190.0], [320.0, -190.0], [320.0, 190.0], [-320.0, 190.0]]"
    text = SIGNALS.read_text()
    assert whole in text
    table = the_table()
    for less, covers in ((4.9, True), (5.1, False)):
        for edge in range(4):
            x0, x1, y0, y1 = (at - (less if k == edge else -9) if at > 0 else at + (less if k == edge else -9)
                              for k, at in enumerate((-298.8, 298.8, -168.1, 168.1)))
            path = tmp_path / "signals.toml"
            path.write_text(text.replace(whole, repr([[x0, y0], [x1, y0], [x1, y1], [x0, y1]])))
            s = script([AHEAD])
            signal_set = signalsref.load(path, table)
            state_set = statesref.load_states(STATES, table, signal_set)

            def cpp():
                rp.cpp(tmp_path, path, table, RATE, inputs_of(s), heads=s.heads, states_file=STATES, more=hr.head_files(tmp_path))

            if covers:
                statesref.States(state_set, statesref.Usual(), RATE, RIG)
                cpp()
                continue
            with pytest.raises(statesref.StatesError):
                statesref.States(state_set, statesref.Usual(), RATE, RIG)
            with pytest.raises(rp.Refused) as refused:
                cpp()
            assert refused.value.key == "looking_away.facing"
