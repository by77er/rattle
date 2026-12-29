#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Run the scoped middleware client against the admission benchmark's pinned libraries."""
import argparse
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT.parent / "docs/effect-design/evidence/composable"))
sys.path.insert(0, str(ROOT / "compiler/cli/scoped"))
sys.path.insert(0, str(ROOT / "compiler/cli/requests"))
from calls import standalone
from routeproof import checks
from tap import AUDIT
from resolution import extract
import measure as m
from lower import Program


def lower(source, routes=None):
    program = Program(source, "workload")
    generated = program.emit()
    shared = {"Identity": False, "Clock": False, "Dispatch": False}
    rows = {"execute": {}, "expiry": {"Clock": False}, "send": shared, "retry": shared, "serve": {}, "main": {}}
    if program.summary()["rows"] != rows:
        raise ValueError(f"unexpected scoped dependencies {program.summary()['rows']}")
    if routes is not None:
        routes.extend(program.routes)
    return generated


def theorem_args(deps):
    return [*m.interfaces(deps), *m.LOGIC, *m.contracts(deps), "--untracked",
            "--antt", "Lib.antt=tests/native_effects/frames/proofs/Lib.antt"]


def reject(root, deps, name, step, edits, diagnostic):
    source = (HERE / "main.rt").read_text()
    for before, after in edits:
        if source.count(before) != 1 or before == after:
            raise ValueError(f"stale mutation in {name}")
        source = source.replace(before, after)
    src = root / f"{name}.rt"
    src.write_text(lower(source))
    output = root / f"{name}.{step}"
    args = theorem_args(deps) if step == "theorem" else m.interfaces(deps)
    run = subprocess.run([m.COMPILER, step, "--crate-name", "workload", *m.FLAGS, *args,
                          "--output", output, src], cwd=ROOT, text=True,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if run.returncode != 1 or output.exists() or diagnostic not in run.stdout:
        raise ValueError(f"unexpected verdict for {name}: {run.stdout}")
    print(f"PASS rejected {name} in {step}", flush=True)


def negatives(root, deps):
    reject(root, deps, "permit", "mir",
           [("yield_now().await;", "yield_now().await; drop(_held); drop(_held);")],
           "may have been moved")
    reject(root, deps, "canceled", "mir",
           [("match send(tick).await {\n        Ok", "drop(pending); match send(tick).await {\n        Ok")],
           "may have been moved")
    reject(root, deps, "wrong_gate", "theorem",
           [("ghost allows = { λ _ job. job.key ≡ 7 }", "ghost allows = { λ _ job. job.key ≡ 8 }"),
            ("job.key == 7", "job.key == 8")], "goal call-requires,")
    reject(root, deps, "wrong_deadline", "theorem",
           [("deadline(tick as u64, 5)", "deadline(tick as u64, 4)")], "`impl-Clock-for-Local-expires` has goals")
    reject(root, deps, "wrong_reply", "theorem",
           [("Ok(job.until)", "Ok(0)")], "`execute` has goals")


def verify_client(root, native):
    deps = m.STD + [root / name for name in m.CRATES.values()]
    source = root / "workload.rt"
    routes = []
    source.write_text(lower((HERE / "main.rt").read_text(), routes))
    theorem = root / "workload.theorem"
    m.invoke("theorem", "workload", theorem, *theorem_args(deps), source)
    m.invoke("typing", "workload", root / "workload.typing", *m.LOGIC, *m.contracts(deps), theorem)
    print("PASS scoped rows, theorem and typing", flush=True)
    if native:
        logic = [*m.LOGIC[:-2], "--logic", "RattleLinuxHost=logic/linux/host/src",
                 "--checked-logic", "bazel-bin/bazel/checked_linux_logic"]
        logic[1] = "bazel-bin/bazel/linux_logic.hashes"
        output = root / "client"
        projection = root / "workload.ir"
        extract(ROOT, [*m.FLAGS, "--crate-name", "workload", *m.interfaces(deps)], source, projection)
        module = root / "Lib.antt"
        module.write_text(standalone([projection]) + checks(routes))
        result = subprocess.run([m.COMPILER, "verdict", "--threads", "1", "--crate-name", "workload",
                        "--output", output, "--antt", f"Lib.antt={module}", *logic, *(base.with_suffix(".theorem") for base in deps),
                        theorem], cwd=ROOT, text=True, stderr=subprocess.PIPE)
        if result.returncode or AUDIT not in result.stderr.splitlines():
            raise RuntimeError(result.stderr)
        print(f"PASS checked {len(routes)} handler arguments against lexical scopes", flush=True)
        if output.with_suffix(".axioms").exists():
            raise RuntimeError("unexpected extra axioms for workload")
        subprocess.run([output], check=True, timeout=30)
        print(f"PASS native scoped middleware ({output.stat().st_size} bytes)", flush=True)
    return deps


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repos", type=Path, help="directory containing rattle-service and rattle-async clones")
    parser.add_argument("--native", action="store_true", help="also check the Linux verdict and run it")
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        print("Pinned sources", m.PINS, flush=True)
        m.snapshot(args.repos, root)
        for package in m.CRATES:
            print("PASS", package, m.verify(root, package), flush=True)
        deps = verify_client(root, args.native)
        negatives(root, deps)


if __name__ == "__main__":
    main()
