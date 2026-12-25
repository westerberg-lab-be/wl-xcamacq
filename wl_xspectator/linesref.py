"""Lines and steps, as `docs/contracts/page-message.md` states them ("Lines", "Steps"): the reference reading, and the
judge that `include/xspectator/lines.hpp` is held to.

- `page_table(signal_set, table, run)` gives the page's table: each signal's kind of line, each keypoint's floor.
- `Lines(signal_set).step(keypoints, status, features)` gives each signal's confidence or level and its threshold.
- `Steps(signals, step_ns, head).add(record, lines)` gathers the sets of a step into one `PageStep`.

Plain and slow on purpose: a judge, never in a session.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

import numpy as np

from wl_xspectator import message, pagemsg
from wl_xspectator.signalsref import SignalSet

_KEYPOINT_KINDS = ("inside", "apart", "seen", "present", "moving")
_WITH_REFERENCE = ("apart", "moving")


@dataclass(frozen=True)
class Line:
    value: float  # NaN for none
    threshold: float  # NaN for none
    level: bool  # a sound's level in dB, not a confidence
    kept: bool = False  # of an earlier set: its camera was not due in this one
    not_due: bool = False  # nothing the signal reads was due, so its state is an earlier set's too


_NO_LINE = Line(math.nan, math.nan, False)


def _floor32(floor: float) -> float:
    """The least f32 at or above `floor`, so an f32 likelihood is under it exactly when it is under the floor."""
    t = np.float32(floor)
    if float(t) < floor:
        t = np.nextafter(t, np.float32(math.inf))
    return float(t)


def _finite32(value) -> float:
    v = float(np.float32(value))
    return v if math.isfinite(v) else math.nan


def _reads(rule) -> list[int]:
    """The keypoints of its camera that a rule reads, the reference pair included."""
    if rule.kind not in _KEYPOINT_KINDS or rule.pair:
        return []
    return list(rule.keypoints) + (list(rule.reference) if rule.kind in _WITH_REFERENCE else [])


def _levels(signal_set: SignalSet) -> list[bool]:
    """Which signals draw a level: a sound's, and an any or all whose members all do."""
    level = [rule.kind == "sound" for rule in signal_set.rules]
    for r in signal_set.order:
        rule = signal_set.rules[r]
        if rule.kind in ("any", "all"):
            level[r] = all(level[i] for i in rule.of)
    return level


def page_table(signal_set: SignalSet, table: message.Table, run: int) -> pagemsg.PageTable:
    signals = tuple(pagemsg.SignalEntry(rule.name, "level" if level else "confidence")
                    for rule, level in zip(signal_set.rules, _levels(signal_set)))
    floors: list[float | None] = [None] * signal_set.keypoints
    for rule in signal_set.rules:
        for k in _reads(rule):
            floors[k] = rule.floor if floors[k] is None else max(floors[k], rule.floor)
    cameras, at = [], 0
    for camera in table.cameras:
        n = len(camera.keypoints)
        cameras.append(pagemsg.PageCamera(camera.role, camera.keypoints, tuple(floors[at : at + n])))
        at += n
    return pagemsg.PageTable(run, signals, tuple(cameras))


class Lines:
    """The reference of C++ `Lines`: one `step` a set, the lines in table order."""

    def __init__(self, signal_set: SignalSet):
        self.set = signal_set
        self.level = _levels(signal_set)
        self.last = [Line(math.nan, _floor32(rule.floor), False) if rule.kind in _KEYPOINT_KINDS else None
                     for rule in signal_set.rules]  # of the last set its camera was due in

    def step(self, keypoints, status, features) -> list[Line]:
        keypoints = np.asarray(keypoints, np.float32).reshape(-1, 3)
        features = np.asarray(features, np.float32).reshape(-1)
        out: list[Line | None] = [None] * len(self.set.rules)
        for r in self.set.order:
            out[r] = self._line(r, keypoints, status, features, out)
        return out  # type: ignore[return-value]

    def _line(self, r: int, keypoints, status, features, out) -> Line:
        rule = self.set.rules[r]
        if rule.kind in ("any", "all"):
            not_due = all(out[i].not_due for i in rule.of)
            sure = [i for i in rule.of if not self.level[i]]
            if not sure:
                return out[rule.of[0]]
            known = [i for i in sure if not math.isnan(out[i].value)]
            if not known:
                return Line(math.nan, out[sure[0]].threshold, False, all(out[i].kept for i in sure), not_due)
            least = min(known, key=lambda i: out[i].value - out[i].threshold)  # min keeps the first of a tie
            return replace(out[least], not_due=not_due)
        if rule.kind == "sound":
            value = math.nan
            if len(features) == self.set.features:
                value = _finite32(features[rule.feature])
            return Line(value, float(np.float32(rule.above)), True)
        if (not rule.pair and len(keypoints) == self.set.keypoints
                and int(status[rule.slot]) == message.Status.NOT_DUE):
            return replace(self.last[r], kept=True, not_due=True)
        self.last[r] = self._judged(rule, keypoints, status)
        return self.last[r]

    def _judged(self, rule, keypoints, status) -> Line:
        threshold = _floor32(rule.floor)
        if rule.pair or len(keypoints) != self.set.keypoints or int(status[rule.slot]) != 0:
            return Line(math.nan, threshold, False)
        likelihoods = [float(keypoints[k][2]) for k in _reads(rule)]
        if rule.kind == "present":
            k = max(math.ceil(rule.share * len(likelihoods)), 1)
            value = sorted((-math.inf if math.isnan(v) else v for v in likelihoods), reverse=True)[k - 1]
        elif all(math.isfinite(v) for v in likelihoods):
            value = min(likelihoods)
        else:
            value = math.nan
        return Line(value if math.isfinite(value) else math.nan, threshold, False)


def _or_none(value: float) -> float | None:
    return None if math.isnan(value) else value


class Steps:
    """The reference of C++ `Steps`. `add` gives the step before this set's, once a set of a later one arrives."""

    def __init__(self, signals: int, step_ns: int, head: message.HeadEntry):
        """`head` is the signals message's table's: with neither a shape nor a calibration, no step says anything of a
        head."""
        if step_ns <= 0:
            raise ValueError("step_ns is not above 0")
        self.signals = signals
        self.step_ns = step_ns
        self.heads = bool(head.shape or head.calibration)
        self.number: int | None = None

    def add(self, record: message.Record, lines) -> pagemsg.PageStep | None:
        if len(record.signals) != self.signals or len(lines) != self.signals:
            raise ValueError(f"a set of {len(record.signals)} states and {len(lines)} lines, not {self.signals}")
        number = record.mid_rig_ns // self.step_ns
        done = None
        if self.number is None or number > self.number:
            if self.number is not None:
                done = self._step()
            self.number, self.lab_us = number, 0
            # Per signal: was it on, its lowest why, the line so far; and whether a set it was due in gave each.
            self.rows = [[False, 0, _NO_LINE, False, False] for _ in range(self.signals)]
            self.head: message.Head | None = None  # of the last set measured, else of the last set
            self.head_set, self.head_why = -1, 0  # its set; the lowest why so far
        elif number < self.number:
            return None  # a set of an earlier step: that number is not sent twice
        if self.lab_us == 0 and record.mid_lab_ns != 0:
            start = record.mid_lab_ns - (record.mid_rig_ns - number * self.step_ns)
            self.lab_us = max(start // 1000, 0)
        head = record.head
        measured = head.state != message.State.NOT_MEASURED
        if not measured:
            self.head_why = min(self.head_why or head.why, head.why)
        # A head that was measured beats one that was not; of two alike, the later set's.
        if self.head is None or (measured, record.set) > (self.head.state != message.State.NOT_MEASURED, self.head_set):
            self.head, self.head_set = head, record.set
        for row, state, line in zip(self.rows, record.signals, lines):
            # What an earlier set said stands only until a set of this step says it anew.
            if not line.not_due and not row[3]:
                row[0], row[1], row[3] = False, 0, True
            if state.state == message.State.ON:
                row[0] = True
            elif state.state == message.State.NOT_MEASURED:
                row[1] = state.why if row[1] == 0 else min(row[1], state.why)
            if not line.kept and not row[4]:
                row[2], row[4] = _NO_LINE, True
            if line.kept and row[4]:
                continue
            kept = row[2]
            better = math.isnan(kept.value) or (line.value > kept.value if line.level else line.value < kept.value)
            if not math.isnan(line.value) and better:
                row[2] = line
            elif math.isnan(kept.value) and math.isnan(kept.threshold):
                row[2] = line
        return done

    def _step(self) -> pagemsg.PageStep:
        signals = []
        for on, why, line, *_ in self.rows:
            state = message.State.ON if on else message.State.NOT_MEASURED if why else message.State.OFF
            signals.append(pagemsg.PageSignal(int(state), 0 if on else why, _or_none(line.value),
                                              _or_none(line.threshold)))
        return pagemsg.PageStep(0, 0, self.number, self.lab_us, tuple(signals), (), self._head())

    def _head(self) -> pagemsg.PageHead | None:
        if not self.heads:
            return None
        provisional = bool(self.head.flags & message.HEAD_PROVISIONAL)
        if self.head.state == message.State.NOT_MEASURED:
            return pagemsg.PageHead(int(message.State.NOT_MEASURED), self.head_why, None, None, provisional, None)
        return pagemsg.PageHead(0, 0, self.head.deg, self.head.deg_error, provisional, None)
