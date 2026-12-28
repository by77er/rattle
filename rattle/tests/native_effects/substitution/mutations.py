# SPDX-License-Identifier: Apache-2.0
"""Substitute two separately compiled handlers and probe their proof obligations."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SCOPED = ROOT / "compiler/cli/scoped"
sys.path.insert(0, str(SCOPED))
from lower import Program
from compare import compare

UNPACK = "let provider::Ticket { value } = ticket;"
RETURN = "return value;"
WRITE = "*slot = value;"
BRANCH_GOAL = "goal returns-then-value-before,"
PROVIDER = {
    "silence": ("    ensures { result ≡ slot.old }\n{",
                "    ensures { result ≡ slot.old }\n    effects {}\n{",
                "`redeem` has goals", "goal swap-allowed,", "DoesNoMore (Replace-swap-allows"),
}

HANDLER = {
    "strong": ("-> u8 {", "-> u8 requires { ticket.value ≡ 42 } {",
               "takes its `ghost`, `requires` and `ensures` clauses from its trait"),
    "return": (RETURN, "return 0;", BRANCH_GOAL, "result = 0", "0 known.args.slot.old"),
    "write": (RETURN, "*slot = 0; return value;", BRANCH_GOAL,
              "args.slot.new ≡ 0", "known.args.slot.new known.args.ticket.value"),
    "alias": (WRITE, "let alias = &mut *slot; *slot = value; *alias = value;",
              "assigned while it is borrowed"),
    "discard": (UNPACK, "if self.skip_equal { return *slot; } " + UNPACK,
                "a value that can't be dropped is lost"),
    "double": (UNPACK, "let stolen = ticket; let provider::Ticket { value: _ } = stolen; " + UNPACK,
               "value may have been moved"),
    "diverge": (RETURN, "loop {}", "goal loop-smaller,", "swap.loop-measure"),
    "panic": (RETURN, "assert!(value != 255); " + RETURN,
              "goal assert!abort-else-value-ne255-allowed,", "swap-panics_only_if"),
}

EXPLICIT = HERE / "explicit"
SCOPED_CALLER = {
    "borrow": ("let b = handle {", "let b = handle { second.skip_equal = false;",
               "assigned while it is borrowed"),
    "reuse": ("provider::redeem(provider::Ticket { value: 11 }, &mut slot)",
              "let ticket = provider::Ticket { value: 11 }; "
              "let _old = provider::redeem(ticket, &mut slot); provider::redeem(ticket, &mut slot)",
              "value may have been moved"),
}

EXPLICIT_CALLER = {
    "borrow": ("let b = {\n        let handler = &mut second;",
               "let b = {\n        let handler = &mut second; second.skip_equal = false;",
               "assigned while it is borrowed"),
    "reuse": ("provider::redeem(provider::Ticket { value: 11 }, &mut slot, handler)",
              "let ticket = provider::Ticket { value: 11 }; "
              "let _old = provider::redeem(ticket, &mut slot, &mut *handler); "
              "provider::redeem(ticket, &mut slot, &mut *handler)",
              "value may have been moved"),
}

LIFETIMES = {
    "live": ("second.skip_equal = false;", "second.skip_equal = false; slot = 12;",
             "assigned while it is borrowed"),
    "escape": ("provider::observe(&slot", "provider::observe({ let local = 7u8; &local }",
               "a borrowed value doesn't live long enough"),
}


def replace(source, before, after):
    if source.count(before) != 1 or before == after:
        raise ValueError(f"expected exactly one edit at {before}")
    return source.replace(before, after)


def build(folder, output, direct, guarded, native=False):
    args = [sys.executable, "-B", SCOPED / "check.py", "--core", "-o", output]
    if native:
        args.append("--native")
    args.extend([f"provider={folder}/provider.rt", f"direct={direct}", f"guarded={guarded}",
                 f"app={folder}/client.rt"])
    return subprocess.run(args, cwd=ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def prove(bundle, work, crate, dependencies, name, text):
    # Reuse the checked interfaces. These checks intentionally stop at the
    # theorem stage, which includes ownership checking and method refinement.
    path = work / f"{name}.rt"
    summaries = [json.loads((bundle / dep / "effects.json").read_text()) for dep in dependencies]
    lowered = Program(text, crate, summaries).emit()
    if name == "control" and lowered != (bundle / crate / "src/guarded.rt").read_text():
        raise ValueError("control did not reproduce the published handler")
    path.write_text(lowered)
    compiler = os.environ.get("RATTLE", "build/effects")
    args = [compiler, "theorem", "--threads", "1", "--crate-name", crate, "--library-crates", "core"]
    contracts = []
    stems = [Path("bazel-bin/library/core/core")] + [bundle / dep / dep for dep in dependencies]
    for stem in stems:
        args += ["--interface", stem.with_suffix(".rti"),
                 "--codegen-interface", stem.with_suffix(".rtc")]
        contracts += ["--contracts", stem.with_suffix(".contracts")]
    logic = (ROOT / "compiler/cli/requests/tests/logic.args").read_text().splitlines()
    args += [*logic, *contracts, "--untracked", "--antt", f"Lib.antt={bundle}/{crate}/proofs/Lib.antt",
             "--output", work / f"{name}.theorem", path]
    return subprocess.run(args, cwd=ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def mutations(folder, bundle, work):
    caller = EXPLICIT_CALLER if folder == EXPLICIT else SCOPED_CALLER
    for crate, src, deps, variants in [
        ("provider", "provider.rt", [], PROVIDER),
        ("guarded", "guarded.rt", ["provider"], HANDLER),
        ("app", "client.rt", ["provider", "direct", "guarded"], caller | LIFETIMES),
    ]:
        text = (folder / src).read_text()
        if crate == "guarded":
            original = prove(bundle, work, crate, deps, "control", text)
            if original.returncode:
                sys.exit(original.stdout)
        for name, (before, after, *expected) in variants.items():
            candidate = replace(text, before, after)
            check = prove(bundle, work, crate, deps, name, candidate)
            if (check.returncode != 1 or (work / f"{name}.theorem").exists()
                    or not all(e in check.stdout for e in expected)):
                sys.exit(f"unexpected result for {name}, expected {expected}\n{check.stdout}")
            print(f"PASS {crate}/{name} rejected at {expected[0]}", flush=True)


def weaker(folder, work):
    # Both weaker implementations satisfy their own specifications.
    # Only the total client has the missing obligations.
    direct = work / "direct.rt"
    guarded = work / "guarded.rt"
    direct.write_text(replace((folder / direct.name).read_text(), "#![total]", "#![never_panics]"))
    guarded.write_text(replace((folder / guarded.name).read_text(), "-> u8 {",
                               "-> u8 panics_only_if { ⊤ } {"))
    output = work / "weak"
    check = build(folder, output, direct, guarded)
    goals = re.findall(r"^ +goal ([^ ,]+), line ", check.stdout, re.M)
    if (check.returncode != 1 or output.exists() or "`main` has goals" not in check.stdout
            or any(f"{crate}: theorem and typing passed" not in check.stdout
                   for crate in ("provider", "direct", "guarded"))
            or sorted(goals) != ["observe-seen-allowed", "redeem-a-ends",
                                 "redeem-b-allowed", "redeem-c-allowed"]):
        sys.exit("unexpected weakened-handler verdict\n" + check.stdout)
    print("PASS total client rejected precisely " + ", ".join(goals), flush=True)


def check_sources():
    for name in ["direct.rt", "guarded.rt"]:
        implementation = (HERE / name).read_text().replace("handler provider::", "impl provider::")
        if implementation != (EXPLICIT / name).read_text():
            raise ValueError(f"implementation drift in {name}")

    def contracts(folder):
        return [line.strip() for name in ("provider.rt", "client.rt")
                for line in (folder / name).read_text().splitlines()
                if line.strip().startswith(("ensures", "requires", "effects", "#!["))]

    if contracts(HERE) != contracts(EXPLICIT):
        raise ValueError("the explicit and scoped clients must prove the same contracts")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", action="store_true", help="run and compare both verified executables")
    args = parser.parse_args()
    check_sources()
    with TemporaryDirectory() as tmp:
        executables = {}
        for label, folder in (("scoped", HERE), ("explicit", EXPLICIT)):
            print(f"Checking {label}", flush=True)
            work = Path(tmp) / label
            work.mkdir()
            bundle = work / "baseline"
            baseline = build(folder, bundle, folder / "direct.rt", folder / "guarded.rt", args.native)
            if baseline.returncode:
                sys.exit(baseline.stdout)
            print(baseline.stdout, end="", flush=True)
            if folder == EXPLICIT:
                for path in bundle.glob("*/src/*.rt"):
                    if path.read_bytes() != (folder / path.name).read_bytes():
                        raise ValueError(f"unexpected change to the explicit control {path.name}")
            if args.native:
                executables[label] = bundle / "checked/app"
                subprocess.run([executables[label]], check=True, timeout=15)
            mutations(folder, bundle, work)
            weaker(folder, work)
        if args.native:
            report = compare(executables)
            print(json.dumps(report, indent=2))
            if not report["identical_bytes"]["app::main"]:
                sys.exit("specialized client code differs")


if __name__ == "__main__":
    main()
