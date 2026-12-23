#!/usr/bin/env python3
"""Writes `tests/fixtures/signals/table.bin`, the table message the signal fixture is read against in C++.

    python3 tools/make_signals_fixture.py            # write it
    python3 tools/make_signals_fixture.py --check    # say whether it is what the code makes now; exit 1 if not

The table is the simulated small rig's (`tests/fixtures/rig/small.toml`): its four cameras' keypoints, its two pairs,
the signals of `tests/fixtures/signals/example.toml` in that file's order, and the sound features
(`wl_xspectator.signalsref.table_of`). Every name in it is a fixture's.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wl_xspectator import message, signalsref, simrig  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures"
TABLE = FIXTURES / "signals" / "table.bin"
SIGNALS = FIXTURES / "signals" / "example.toml"
RIG = FIXTURES / "rig" / "small.toml"


def table() -> message.Table:
    run = simrig.draw(simrig.Script(), RIG, 0.01, 0)
    return signalsref.table_of(run, signalsref.signal_names(SIGNALS))


def table_message(t: message.Table) -> bytes:
    return message.pack_table(message.Header(message.Kind.TABLE, 1, message.table_id(t), 0), t)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--check", action="store_true", help="compare, write nothing")
    args = parser.parse_args(argv)
    made = table_message(table())
    if args.check:
        same = TABLE.exists() and TABLE.read_bytes() == made
        print(f"{TABLE.relative_to(ROOT)}: {'the same' if same else 'DIFFERS'}")
        return 0 if same else 1
    TABLE.write_bytes(made)
    print(f"wrote {TABLE.relative_to(ROOT)}, {len(made)} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
