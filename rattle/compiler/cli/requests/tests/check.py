# SPDX-License-Identifier: Apache-2.0
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from policy import Incomplete, Program

folder = Path(sys.argv[1])
rows = Program(folder / "rows.ir")
for root, via, expected in [
    ("both", None, 2), ("both", "left", 1), ("both", "right", 1),
    ("twice", None, 2), ("choose", None, 1), ("gated", None, 2),
    ("bypass", None, 1), ("choose_left", None, 1), ("offline", None, 0),
    ("permit_twice", None, 2),
]:
    peak, issues = rows.check("rows::" + root, "rows::Clock::millis", via=via)
    if peak != expected or bool(issues) != (expected > 1):
        raise RuntimeError((root, via, peak, issues))
    print("PASS", root, via or "*", peak)

limits = Program(folder / "limits_demo.ir")
for name in ("repeat", "again"):
    try:
        limits.check("limits_demo::" + name, "limits_demo::Clock::millis")
    except Incomplete as error:
        print("PASS", name, "incomplete", error)
    else:
        raise RuntimeError("unsupported control flow accepted")

from certify import generate

records = [line.split("\t") for line in (folder / "limits_demo.ir").read_text().splitlines()]
for name, reason in [("repeat", "unsupported control flow"), ("again", "recursive helper"),
                     ("unknown", "missing helper body")]:
    data = records
    if name == "unknown":
        data = records + [["fn", "0", "limits_demo::unknown"], ["flow", "0", "0", "call v1 1"]]
    try:
        generate(data, {"test": {"root": "limits_demo::" + name,
                                 "operation": "limits_demo::Clock::millis", "compose": True}})
    except ValueError as error:
        if reason not in str(error):
            raise
        print("PASS composition refused", name, reason)
    else:
        raise RuntimeError("unsupported composition accepted")
