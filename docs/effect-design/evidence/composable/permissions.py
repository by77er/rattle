#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check receiver and argument sensitivity through pinned library interfaces."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess as sp
import tempfile

import measure as m


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(root):
    source = m.HERE / "clients/permissions.rt"
    deps = m.STD + [root / name for name in ("async_core", "async_kit", "rattle_service", "effects")]
    proof = [*m.LOGIC, *m.contracts(deps)]
    args = [*m.interfaces(deps), *proof, "--untracked",
            "--antt", "Lib.antt=tests/native_effects/frames/proofs/Lib.antt"]
    theorem = root / "limits.theorem"
    m.invoke("theorem", "limits", theorem, *args, source)
    m.invoke("typing", "limits", root / "limits.typing", *proof, theorem)
    print("PASS independent caller theorem and typing", flush=True)
    body = source.read_text()
    controls = {}
    for label, old, new, fn, goal in CONTROLS:
        if body.count(old) != 1:
            raise RuntimeError(f"stale mutation {label}")
        changed = root / f"{label}.rt"
        changed.write_text(body.replace(old, new))
        result = sp.run([m.COMPILER, "theorem", "--crate-name", "limits", *m.FLAGS,
                         "--output", root / f"{label}.theorem", *args, changed],
                        text=True, cwd=m.RATTLE, capture_output=True)
        if not result.returncode or f"error: `{fn}` has goals" not in result.stderr or goal not in result.stderr:
            raise RuntimeError(f"unexpected {label} result: {result.stderr[:1500]}")
        print("PASS rejected", label, flush=True)
        controls[label] = {"function": fn, "diagnostic": goal}
    return {"caller_sha256": digest(source), "theorem": True, "typing": True, "rejected": controls}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repos", type=Path, help="parent of rattle-service and rattle-async")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    data = {"library_revisions": m.PINS, "compiler_sha256": digest(m.COMPILER), "packages": {}}
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        m.snapshot(args.repos, root)
        (root / "effects").symlink_to(m.RATTLE / "effects", target_is_directory=True)
        m.CRATES["effects"] = "effects"
        for package in ("service", "core", "kit", "effects"):
            m.verify(root, package)
            print("PASS", package, flush=True)
            data["packages"][package] = digest(root / f"{m.CRATES[package]}.rti")
        data["result"] = check(root)
        if digest(m.COMPILER) != data["compiler_sha256"]:
            raise RuntimeError("compiler changed during verification")
    args.output.write_text(json.dumps(data, indent=2) + "\n")


CONTROLS = [
    ("lost_left", "(C-Check.check-allows this-call gate request) ∪ ", "", "observe", "run-allowed"),
    ("lost_right", " ∪ (F-Future.poll-allows this-call task ctx)", "", "observe", "run-allowed"),
    ("gate", "check(left, a)", "check(right, a)", "middleware", "check-allowed"),
    ("request", "check(left, a)", "check(left, b)", "middleware", "check-allowed"),
    ("task", "advance(left, ctx)", "advance(right, ctx)", "poll_left", "advance-allowed"),
    ("context", "advance(left, ctx)", "advance(left, other)", "poll_left", "advance-allowed"),
    ("guard", "gate.call(request)", "gate.call(other)", "guarded", "call-requires"),
    ("authorize", "{\n    gate.call(request)", "    effects {}\n{\n    gate.call(request)", "guarded", "call-allowed"),
    ("select", "{\n    Future::poll(pair, ctx)", "    effects {}\n{\n    Future::poll(pair, ctx)", "combined", "poll-allowed"),
]


if __name__ == "__main__":
    main()
