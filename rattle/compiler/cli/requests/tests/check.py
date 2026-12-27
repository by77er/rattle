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

from certify import generate_tree, join_crates

# Two records for one imported operation are normal. Two definitions for
# one function ID would let concatenation change what discover() sees.
operation = ["op", "lib::Clock::read", "42", "0"]
client = [operation, ["fn", "7", "app::main"],
          ["flow", "7", "0", "call v1 9"], ["flow", "7", "0", "call v1 9"]]
library = [operation, ["fn", "9", "lib::read"], ["flow", "9", "0", "request v1 lib::Clock::read"]]
policy = {"reads": {"root": "app::main", "operation": operation[1], "maximum": 2}}
joined = join_crates([client, library])
if joined.count(operation) != 1 or joined.count(client[-1]) != 2:
    raise RuntimeError("joining changed call multiplicity")
verdict = generate_tree(joined, policy, verdict=True)
if "src.read" in verdict or "bodies 9" not in verdict or "reads_native" not in verdict:
    raise RuntimeError("missing linked proof")
print("PASS cross-crate plan")
methods = [["impl", "17", operation[1]], ["local_impl", "21", "lib::impl-Clock", "17"]]
parallel = generate_tree(joined + methods, policy, verdict=True)
meter, = (line for line in parallel.splitlines() if line.startswith("reads_rates_global ="))
if "pub reads_concurrent" not in parallel or "pub reads_rates_global_prices" not in parallel:
    raise RuntimeError("missing all-thread proof")
if "(eqb id 17) 1" not in meter or "eqb id 9" in meter:
    raise RuntimeError("global count must charge the method once and skip its wrapper")
print("PASS all-thread method prices")
for dependencies, reason in [
    ([], "missing helper body"),
    ([library, library], "duplicate function ID"),
    ([library + [["flow", "9", "0", "opaque"]]], "unsupported control flow"),
    ([library, [["op", operation[1], "42", "1"]]], "expected one"),
]:
    try:
        generate_tree(join_crates([client] + dependencies), policy, verdict=True)
    except ValueError as error:
        if reason not in str(error):
            raise
        print("PASS verdict refused", reason)
    else:
        raise RuntimeError("ambiguous or missing dependency accepted")
