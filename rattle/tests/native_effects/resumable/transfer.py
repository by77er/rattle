#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compare one concrete suspended program with an independent E01 model."""

import argparse
import os
import subprocess
import tempfile
from itertools import product
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "semantics"))
from machine import Call, Cancel, Done, Handle, Machine, Operation, Request, Resource, Resume, bind, key


def reference(seed, mask, stop):
    """Use no lowering metadata or generated identifiers in the oracle."""
    ask = Operation("Read.ask", int, "optional")
    slot = seed
    events = []

    def resource(body, digit):
        def release():
            events.append(digit)
            return Done(None)
        return Resource(body, release, release)

    def fetch(arg):
        def returned(value):
            events.append(value)
            return Done(value)
        return resource(bind(Request(ask, arg, "left"), returned), 11)

    def received(first):
        nonlocal slot
        slot = first

        def combine(second):
            events.append(second)
            return Done(first | second)
        return bind(Request(ask, first, "right"), combine)

    def finish(combined):
        def commit(last):
            nonlocal slot
            slot = last
            return Done(last ^ combined)
        return Call(lambda: fetch(combined), commit)

    def right(arg, continuation):
        events.extend((9, arg))
        return Cancel(continuation, 7) if stop == 2 else Resume(continuation, arg ^ 2)

    def left(arg, continuation):
        events.extend((8, arg))
        site = 1 if machine.counts[key(ask, "left")] == 1 else 3
        return Cancel(continuation, 255) if stop == site else Resume(continuation, arg ^ mask)

    pair = resource(Call(lambda: fetch(seed), received), 12)
    inner = Handle(pair, {key(ask, "right"): right}, lambda x: Done(x ^ 1))
    flow = resource(bind(inner, finish), 10)
    machine = Machine(Handle(flow, {key(ask, "left"): left}, lambda x: Done(x ^ 2)))
    result = machine.run()
    if not isinstance(result, Done) or not 0 < len(events) <= 16 or events[0] != 8:
        raise ValueError((result, events))
    if any(not 0 <= n < 16 for n in events):
        raise ValueError(events)
    trace = int("".join(format(n, "x") for n in events), 16)
    return result.value, slot, trace


CASES = list(product((1, 2), (1, 4), range(4)))


def harness():
    lines = ["", "fn main() -> u8 {"]
    for i, args in enumerate(CASES, 1):
        expected = reference(*args)
        lines.append(f"    match observe{args} {{ {expected} => (), _ => return {64+i}, }}")
    lines.append("    0\n}\n")
    return "\n".join(lines)


# All mutants are type-correct. The last column gives the first differing
# case, so a compiler failure, a panic or a timeout cannot pass as a kill.
MUTANTS = {
    "instance": ("pair(log, slot, rattle_scope_arg0, rattle_scope_1_borrow)",
                 "pair(log, slot, rattle_scope_1_borrow, rattle_scope_arg0)", 1),
    "payload": (".request(first).await", ".request(first ^ 1).await", 1),
    "response": (".request(key).await", ".request(key).await ^ 1", 1),
    "caller": ("fetch(log, combined,", "fetch(log, *slot,", 1),
    "loan": ("*slot = first;", "", 4),
    "state": ("site = 3;", "site = 1;", 4),
    "cleanup": ("let _pair = Guard { log, id: 12 };", "drop(Guard { log, id: 12 });", 1),
    "inner_cancel": ("_ => { 7 }", "_ => { 6 }", 3),
    "outer_cancel": ("_ => { 255 }", "_ => { 0 }", 2),
}


def mutants(path):
    expected = harness()
    generated = path.read_text()
    if not generated.endswith(expected):
        raise ValueError("not a current transfer harness")
    body = generated[:-len(expected)]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name, (site, edit, first) in MUTANTS.items():
            if body.count(site) != 1:
                raise ValueError(f"mutation {name} requires one site matching {site!r}")
            src = root / f"{name}.rt"
            exe = root / name
            src.write_text(body.replace(site, edit) + expected)
            # Only the counterexamples use the unproved compiler. The
            # unchanged executable has already passed an unconditional verdict.
            subprocess.run([
                os.environ.get("RATTLE", "build/effects"), "build", "--unproved",
                "--threads", "1", "--crate-name", "transfer", "--output", exe,
                "--library-crates", "core", "core=library/core/src/lib.rt",
                "resumable=effects/resumable/src/lib.rt,core",
                f"transfer={src},core,resumable",
            ], check=True)
            status = subprocess.run([exe], timeout=10).returncode
            if status != 64 + first:
                raise ValueError(f"{name}: expected exit {64+first}, got {status}")
            print(f"PASS detected {name} divergence for {CASES[first-1]}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mutants", type=Path)
    args = parser.parse_args()
    if args.mutants:
        mutants(args.mutants)
    else:
        sys.stdout.write(harness())
