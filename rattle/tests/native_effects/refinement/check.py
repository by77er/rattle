#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check a generated coroutine against the suspension model in its own Rattle proof."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SCOPED = ROOT / "compiler/cli/scoped"
sys.path.insert(0, str(SCOPED))
from combined import Program
from lower import Diagnostic


def replace(text, old, new):
    if text.count(old) != 1 or old == new:
        raise ValueError(f"stale edit: {old}")
    return text.replace(old, new)


def assemble(tmp):
    src = tmp / "src/main.rt"
    src.parent.mkdir()
    shutil.copyfile(HERE / "main.rt", src)
    proofs = tmp / "proofs"
    shutil.copytree(HERE / "proofs", proofs)
    # The same modules are checked inside the application theorem. Only the
    # enclosing AnTT library name changes when they move into proofs/.
    model = HERE.parent / "semantics/src"
    shutil.copyfile(model / "Trees.antt", proofs / "Trees.antt")
    suspension = replace((model / "Suspension.antt").read_text(),
                         "from effects.Trees", "from Rattle.refinement.crate.proofs.Trees")
    (proofs / "Suspension.antt").write_text(suspension)
    return src


def clauses():
    text = (HERE / "main.rt").read_text()
    start = text.index("    handle\n")
    prefix, scope = text[:start], text[start:]
    named = replace(scope, "ensures { slot.new", "ensures paid { slot.new")
    lowered = Program(prefix + named, "refinement").emit()
    if "ensures paid {" not in lowered:
        raise ValueError("lost a named wrapper clause")
    for before, after, expected in (
        ("requires {", "requires unexpected name {", "expected a braced handler body clause"),
        ("{\n        reserve(slot)\n    }", "", "missing handled block after clauses"),
    ):
        try:
            Program(prefix + replace(scope, before, after), "refinement")
        except Diagnostic as exc:
            if expected not in str(exc):
                raise
        else:
            raise ValueError(f"accepted malformed clause: {after}")
    print("PASS wrapper clause parsing", flush=True)


def check(tmp, native):
    src = assemble(tmp)
    bundle = tmp / "verified"
    subprocess.run([sys.executable, "-B", SCOPED / "check.py", "--core", "--suspend",
                    f"refinement={src}", "-o", bundle, *(["--native"] if native else [])], check=True)
    app = bundle / "refinement"
    report = json.loads((app / "frames.json").read_text())
    sites = sorted((e["caller"], e["target"], e["sites"]) for e in report["edges"]
                   if e["target"] in ("request", "request_counted"))
    if sites != [("refinement::classify", "request", 1), ("refinement::reserve", "request_counted", 1)]:
        raise ValueError(f"unexpected request sites in the MIR audit: {sites}")
    if native:
        proof = (bundle / "checked/Lib.antt").read_text()
        if proof.count("pub charge_operand_0 : poll_port ") != 1:
            raise ValueError("missing linked counter at Reserve.ask")
        subprocess.run([bundle / "checked/app"], check=True, timeout=15)
    print("PASS typed suspension proof and frame audit", flush=True)
    return bundle


def reject(tmp, bundle, file, before, after, diagnostic):
    app = bundle / "refinement"
    bad = tmp / "mutant"
    shutil.copytree(app / "proofs", bad / "proofs")
    source = (HERE / "main.rt").read_text()
    if file == "main.rt":
        source = replace(source, before, after)
    else:
        path = bad / "proofs" / file
        path.write_text(replace(path.read_text(), before, after))
    src = bad / "main.rt"
    src.write_text(Program(source, "refinement").emit())
    reject_proof(bad, "refinement", src, after, (diagnostic,), [bundle / "resumable/resumable"])


def reject_callbacks(tmp):
    runtime = ROOT / "effects/resumable"
    for before, after, label, diagnostics in (
        ("""((known.args.self.old.action, known.in-Asked.field-0, known.in-Some.field-0) ∷ events,
              (accepted, steps))""", "(events, steps)", "omitted accepted callback",
         ("known.borrow-action.new", "known.args.self.old.action")),
        ("inr known.in-Forward.field-0", "inr known.in-Asked.field-0", "substituted upstream payload",
         ("known.in-Forward.field-0", "known.in-Asked.field-0")),
    ):
        bad = tmp / "mutant"
        shutil.copytree(runtime / "proofs", bad / "proofs")
        path = bad / "proofs/Lib.antt"
        path.write_text(replace(path.read_text(), before, after))
        reject_proof(bad, "resumable", runtime / "src/lib.rt", label, diagnostics, [])


def reject_proof(bad, crate, src, after, diagnostics, dependencies):
    logic = (ROOT / "compiler/cli/requests/tests/logic.args").read_text().splitlines()
    out = bad / "app.theorem"
    args = [os.environ.get("RATTLE", "build/effects"), "theorem", "--threads", "1", "--library-crates",
            "core", "--crate-name", crate, *logic, "--untracked", "--output", out]
    for base in (ROOT / "bazel-bin/library/core/core", *dependencies):
        args += ["--interface", base.with_suffix(".rti"), "--codegen-interface", base.with_suffix(".rtc"),
                 "--contracts", base.with_suffix(".contracts")]
    for proof in sorted((bad / "proofs").glob("*.antt")):
        args += ["--antt", f"{proof.name}={proof}"]
    run = subprocess.run([*args, src], cwd=ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if run.returncode != 1 or out.exists() or any(d not in run.stdout for d in diagnostics):
        raise ValueError(f"unexpected verdict for {after}: {run.stdout}")
    print(f"PASS rejected {after.strip()}", flush=True)
    shutil.rmtree(bad)


def negatives(tmp, bundle):
    reject_callbacks(tmp)
    for file, before, after, diagnostic in (
        ("main.rt", "guard = Guard { slot, keep: false }", "guard = Guard { slot, keep: true }",
         "goal await-reply-canceled"),
        ("main.rt", "        canceled { slot.new ≡ 0", "        canceled { slot.new ≡ 1",
         "goal await-reserve-canceled"),
        ("main.rt", "let reply = perform Reserve.ask(1);",
         "let _ignored = perform Reserve.ask(1); let reply = perform Reserve.ask(1);",
         "`reserve` has goals"),
        ("Lib.antt", "dropped.0 in", "dropped.1 in", "hidden.Drop"),
        ("Endpoint.antt", "response (Some x) = Ready x", "response (Some x) = Pending", "Ready x"),
        ("main.rt", "once k => k.resume(amount == 300)", "=> None", "expected type `⊥`"),
        ("main.rt", "70001 } else { 70000", "70002 } else { 70000", "`classify` has goals"),
        ("Bridge.antt", "fee _ = 1", "fee _ = 2", "well_typed"),
    ):
        reject(tmp, bundle, file, before, after, diagnostic)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", action="store_true")
    args = parser.parse_args()
    clauses()
    with TemporaryDirectory() as temp:
        tmp = Path(temp)
        negatives(tmp, check(tmp, args.native))


if __name__ == "__main__":
    main()
