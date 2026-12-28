#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Exercise each named workload mutation. Print JSON only after all selected checks pass."""
import argparse
from collections import Counter
from dataclasses import dataclass
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from typing import Callable

import corpus as c
from machine import Rejected

HERE = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Mutation:
    guarantee: str
    edit: str
    make: Callable
    event: int | None
    observed: object
    related_source: str


def request(op, arg=None):
    return "request", ("default", op), arg


def resume(op, reply):
    return "resume", ("default", op), reply


MUTATIONS = {
    "clock": Mutation("Inner read observes the shadowing clock", "Remove the inner handler",
                      lambda: c.clock(shadow=False), 3, resume("Clock.now", 20), "scoped/clock.rt"),
    "logging": Mutation("Forward exactly the incremented value", "Drop the increment",
                        lambda: c.logging(increment=0), 1, request("Log.note", 4), "scoped/log.rt"),
    "storage": Mutation("Store 9 before reading k", "Write 8",
                        lambda: c.storage(write_value=8), 0, request("Store.write", ("k", 8)),
                        "scoped/instances.rt"),
    "instances": Mutation("Only Destination accepts writes", "Write through Source",
                          lambda: c.instances(target="Source"), None,
                          "unhandled ('Source', 'Store.put')", "scoped/instances.rt"),
    "recovery": Mutation("Failure bypasses the caller suffix", "Resume the failed request",
                         lambda: c.recovery(resume=True), 1, resume("Recover.fail", 7),
                         "resumable/cleanup.rt"),
    "retries": Mutation("A third attempt can succeed", "Stop after two failures",
                        lambda: c.retries(limit=2), 4, None, "retry/src/main.rt"),
    "choice": Mutation("Run the second branch with true", "Repeat the first response",
                       lambda: c.choice(second=False), 4, resume("Choice.pick", False),
                       "resumable/branches.rt"),
    "generator": Mutation("Second emission is 2", "Repeat the first emission",
                          lambda: c.generator(second=40), 4, request("Stream.emit", 40),
                          "resumable/generator.rt"),
    "generator-stop": Mutation("Stop after the first yield", "Ignore the stop signal",
                               lambda: c.generator(cancel=True, ignore_stop=True), 3,
                               resume("Stream.emit", None), "resumable/generator.rt"),
    "async": Mutation("Wait on both input slots", "Poll the first slot twice",
                      lambda: c.asynchronous(second_index=0), 3,
                      request("Async.wait", 0), "resumable/task.rt"),
    "guard": Mutation("Release the inner guard first", "Swap release ranks",
                      lambda: c.guard(reverse=True), 2, request("Guard.release", (1, True)),
                      "resumable/cleanup.rt"),
    "transaction": Mutation("Commit after approval", "Roll back an approved transaction",
                            lambda: c.transaction(True, invert=True), 2,
                            request("Transaction.finish", "rollback"), "resumable/reservation.rt"),
    "rollback": Mutation("Roll back on cancellation", "Commit a cancelled transaction",
                         lambda: c.transaction(False, invert=True), 2,
                         request("Transaction.finish", "commit"), "resumable/reservation.rt"),
    "checkout": Mutation("Log the approval ID", "Log the amount instead",
                         lambda: c.checkout(log_field=1), 5, resume("Log.approved", 25),
                         "checkout/src/main.rt"),
    "expired": Mutation("Expiry prevents authorization", "Ignore expiry",
                        lambda: c.checkout(tick=9, ignore_expiry=True), 2,
                        request("Payment.authorize", (42, 25)), "checkout/src/main.rt"),
    "cancel": Mutation("Cancellation prevents authorization", "Ignore cancellation",
                       lambda: c.checkout(cancel=True, ignore_cancel=True), 2,
                       request("Payment.authorize", (42, 25)), "checkout/src/main.rt"),
    "mixed": Mutation("Resume under the enclosing clock", "Return the wrong tick after resume",
                      lambda: c.mixed(clock_value=0), 4, resume("Clock.now", 0), "scoped/mixed.rt"),
}


def rejection(name, baseline, mutant):
    changed = mutant.make()
    if (not c.same(changed.trace, baseline.trace) or not c.same(changed.result, baseline.result)
            or not c.same(changed.replies, baseline.replies)):
        raise ValueError(f"{name}: mutation also changed the oracle")
    try:
        changed.run()
    except c.TraceMismatch as error:
        index = mutant.event
        if index is None:
            raise
        expected = baseline.trace[index] if index < len(baseline.trace) else None
        if not c.same(error.divergence, (index, expected, mutant.observed)):
            raise
        return str(error)
    except Rejected as error:
        if mutant.event is not None or str(error) != mutant.observed:
            raise
        return str(error)
    raise ValueError(f"{name}: mutation survived")


def model():
    if MUTATIONS.keys() != c.CASES.keys():
        raise ValueError(f"unmatched workloads: {MUTATIONS.keys() ^ c.CASES.keys()}")
    rows = {}
    for name, build in c.CASES.items():
        mutant = MUTATIONS[name]
        if not (HERE.parent / mutant.related_source).is_file():
            raise ValueError(f"missing related fixture: {mutant.related_source}")
        case = build()
        result = case.run()
        reason = rejection(name, case, mutant)
        counts = Counter(e[1] for e in case.trace if e[0] == "request")
        if not counts:
            raise ValueError(f"{name}: no requests")
        for key, count in counts.items():
            try:
                build().run({key: count - 1})
            except Rejected as error:
                if str(error) != f"over budget for {key}":
                    raise
            else:
                raise ValueError(f"{name}: accepted undercount of {key}")
        rows[name] = dict(guarantee=mutant.guarantee, result=result, mutation=mutant.edit,
                          rejected_at=reason, undercounts=len(counts),
                          related_source_only=mutant.related_source)
    return rows


def controls():
    from account import unique, verify
    from route import Audit, certificate

    expected = c.clock().run()
    rows = {}
    compiler = HERE.parents[2] / "compiler/cli/scoped/check.py"
    for name in ("original", "explicit", "scoped"):
        src = HERE / "controls" / f"{name}.rt"
        text = src.read_text()
        if text.count("{ 20 }") != 1:
            raise ValueError(f"{name}: ambiguous clock mutation")
        with TemporaryDirectory() as tmp:
            out = Path(tmp) / "checked"
            cmd = [sys.executable, "-B", compiler, "--core"]
            subprocess.run([*cmd, "--native", f"app={src}", "-o", out],
                           stdout=sys.stderr, check=True)
            lowered = (out / "app/src" / src.name).read_text()
            if name == "scoped":
                summary = json.loads((out / "app/effects.json").read_text(), object_pairs_hook=unique)
                auditor = Audit()
                auditor.check("app", text, lowered, summary)
                if len(auditor.edges) != 4:
                    raise ValueError("expected three forwarded arguments and one receiver")
                verify(certificate(auditor.edges))
            elif lowered != text:
                raise ValueError(f"scoped elaboration changed the {name} control")
            actual = subprocess.run([out / "checked/app"], timeout=15).returncode
            if actual != expected:
                raise ValueError(f"{name}: expected exit {expected}, got {actual}")
            edited = Path(tmp) / src.name
            edited.write_text(text.replace("{ 20 }", "{ 21 }"))
            bad = Path(tmp) / "invalid"
            process = subprocess.run([*cmd, f"app={edited}", "-o", bad],
                                     capture_output=True, text=True)
            diagnostic = process.stderr + process.stdout
            goal = "outer" if name == "original" else "impl-Clock-for-Outer-now"
            reason = "⟦result ≤ 20⟧ where result = 21"
            if (process.returncode != 1 or bad.exists() or f"`{goal}` has goals" not in diagnostic
                    or "goal returns," not in diagnostic or reason not in diagnostic):
                raise ValueError(f"{name}: unexpected mutation outcome\n{diagnostic}")
            rows[name] = dict(source=f"controls/{src.name}", native_exit=actual,
                              mutation="Outer returns 21", rejected_at=f"{goal}: {reason}")
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiled", action="store_true", help="also verify and run clock controls")
    args = parser.parse_args()
    print(json.dumps(dict(model=model(), compiled_clock=controls() if args.compiled else None),
                     ensure_ascii=False, indent=2))
