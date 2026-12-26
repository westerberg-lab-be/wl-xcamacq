#!/usr/bin/env python3
"""Times C++'s `Body` on a simulated session, block by block, and writes the record: docs/measurements/simulation/.

    nice .venv/bin/python tools/measure_body.py --machine "a laptop with ..." --out <record.md>

The same 60 s are given `--runs` times over, in blocks of 10 ms, through `xspectator_replay --body`, which times each call of
`block`. Of each block the shortest of all runs is kept: what the work itself takes, without what else the machine did. So this says
nothing of how late a busy machine is. The longest block is the one in which a start's watched stretch is judged all at once.
"""

from __future__ import annotations

import argparse
import datetime
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import test_body as tb  # noqa: E402

SECONDS, BLOCK_MS = 60.0, 10


def main() -> None:
    ask = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ask.add_argument("--machine", required=True, help="the kind of machine, never its name")
    ask.add_argument("--runs", type=int, default=20)
    ask.add_argument("--out", type=Path, required=True)
    args = ask.parse_args()
    lines = [f"# Simulation: how long `Body` takes a block ({datetime.date.today()})", "",
             f"**Not the rig's: {args.machine}, in ordinary use, on simulated signals.** Written by `tools/measure_body.py --runs "
             f"{args.runs}`: {SECONDS:g} s in blocks of {BLOCK_MS} ms, each block's shortest time of {args.runs} runs. It says what the "
             "work takes, not how late a busy machine is.", "",
             "| Sensor | Card, samples a second | Median block, µs | Longest block, µs | It ends at, s |", "|---|---:|---:|---:|---:|"]
    for rate in (2000.0, 50_000.0):
        card = replace(tb.CARD, rate_hz=rate)
        body = tb._body(seconds=SECONDS, card=card)
        for channel, facts, settings in (("PULSE", tb.PULSE, tb.HEART), ("BREATH", tb.BREATH, tb.BREATHS)):
            with tempfile.TemporaryDirectory() as folder:
                took = np.min([tb._cpp(Path(folder), channel, body.volts, (), facts, settings, card,
                                       round(rate * BLOCK_MS / 1000))["block_ns"] for _ in range(args.runs)], axis=0) / 1000
            lines.append(f"| {channel} | {rate:g} | {np.median(took):.1f} | {took.max():.1f} | "
                         f"{(took.argmax() + 1) * BLOCK_MS / 1000:.2f} |")
    lines += ["", "The longest is a start: the watched stretch, 667 ms of the pulse and 6000 of the breath with the tests' settings, is "
              "judged at once when it is whole, as the contract says."]
    args.out.write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
