#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Direct, serial source and proof measurements on pinned library snapshots."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
RATTLE = HERE.parents[3] / "rattle"
PINS = {
    "rattle-service": "789d9fb93e6ef798697026e61920ef11f444fd8e",
    "rattle-async": "9760a3cc0c571c3e7591f9cf216fabe855634e33",
}
CRATES = {"service": "rattle_service", "core": "async_core", "runtime": "rattle_async", "kit": "async_kit"}
LIBS = "core,os,access,global,alloc,heap,std"
FLAGS = ["--threads", "1", "--library-crates", LIBS]
COMPILER = RATTLE / "build/effects"
LOGIC = (RATTLE / "compiler/cli/requests/tests/logic.args").read_text().splitlines()
STD = [Path("bazel-bin/library") / n / n for n in LIBS.split(",")]


def snapshot(root, dest):
    for repo, revision in PINS.items():
        paths = ["service"] if repo == "rattle-service" else ["core", "runtime", "kit"]
        archive = sp.check_output(["git", "-C", root / repo, "archive", revision, *paths])
        sp.run(["tar", "-xf", "-", "-C", dest], input=archive, check=True)


def metrics(directory):
    source = [p.read_text() for p in sorted((directory / "src").rglob("*.rt"))]
    body = re.sub(r"//[^\n]*", "", "\n".join(source))
    return {
        "source_lines": sum(len(s.splitlines()) for s in source),
        "proof_lines": sum(len(p.read_text().splitlines()) for p in (directory / "proofs").rglob("*.antt")),
        "spec_lines": sum(len(p.read_text().splitlines()) for p in (directory / "specs").rglob("*.antt")),
        **{attr: len(re.findall(r"#!?\[" + attr + r"\]", body)) for attr in ("unconfined", "never_panics", "total", "partial")},
        **{kw: len(re.findall(r"\b" + kw + r"(?:\s+[\w-]+)?\s*\{", body))
           for kw in ("effects", "total_if", "panics_only_if", "requires", "ensures", "canceled")},
    }


def files(root, flag):
    return [arg for p in sorted(root.rglob("*.antt")) for arg in (flag, f"{p.relative_to(root)}={p}")]


def invoke(step, crate, out, *args):
    start = time.monotonic()
    sp.run([COMPILER, step, "--crate-name", crate, *FLAGS, "--output", out, *args], cwd=RATTLE, check=True)
    return round(time.monotonic() - start, 3)


def interfaces(deps):
    return [arg for base in deps for arg in ("--interface", base.with_suffix(".rti"),
                                             "--codegen-interface", base.with_suffix(".rtc"))]


def contracts(deps):
    return [arg for base in deps for arg in ("--contracts", base.with_suffix(".contracts"))]


def verify(root, package):
    crate = CRATES[package]
    directory = root / package
    src = directory / "src/lib.rt"
    base = root / crate
    deps = STD + ([root / "async_core"] if package in ("runtime", "kit") else [])
    view = interfaces(deps)
    proof = [*LOGIC, *contracts(deps)]
    elapsed = {}
    elapsed["interface"] = invoke("interface", crate, base.with_suffix(".rti"), *view, "--codegen-output", base.with_suffix(".rtc"), src)
    elapsed["contracts"] = invoke("contracts", crate, base.with_suffix(".contracts"), *view, *proof,
                                   *files(directory / "specs", "--antt"), "--untracked", src)
    elapsed["theorem"] = invoke("theorem", crate, base.with_suffix(".theorem"), *view, *proof,
                                 *contracts([base]), *files(directory / "proofs", "--antt"), "--untracked", "--sliced", src)
    elapsed["typing"] = invoke("typing", crate, base.with_suffix(".typing"), *proof, "--sliced", base.with_suffix(".theorem"))
    return elapsed


def write_client(root, version):
    path = root / f"{version}.rt"
    path.write_text((HERE / "common.rt").read_text() + "\n" + (HERE / f"{version}.rt").read_text())
    if version == "explicit":
        return path
    lowered = root / "generated.rt"
    sp.run([sys.executable, "compiler/cli/scoped/lower.py", "--crate", "bench",
            path, "-o", lowered], cwd=RATTLE, check=True)
    return lowered


def compare(root, version):
    authored = (root / f"{version}.rt").read_text()
    source = root / ("generated.rt" if version == "scoped" else "explicit.rt")
    changed = source.read_text().replace("let until = deadline", "let _twice = (_permit, _permit);\n    let until = deadline")
    if changed == source.read_text():
        raise RuntimeError("permit mutation no longer applies")
    mutation = root / "duplicate.rt"
    mutation.write_text(changed)
    deps = STD + [root / c for c in CRATES.values()]
    run = sp.run([COMPILER, "mir", "--crate-name", "bench", *FLAGS, "--output", root / "negative.mir",
                  *interfaces(deps), mutation], cwd=RATTLE, text=True, stderr=sp.PIPE)
    if run.returncode == 0 or "may have been moved" not in run.stderr:
        raise RuntimeError(f"unexpected permit reuse result\n{run.stderr}")
    return {
        "rejected_permit_reuse": True,
        "author_lines": len(authored.splitlines()),
        "unconfined": authored.count("#[unconfined]"),
        "gate_bounds": authored.count(": Gate>"),
        "gate_parameters": authored.count("gate: &G"),
        "gate_bindings": authored.count("Gate =>"),
        "checked_source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
    }


def client(root, version):
    src = write_client(root, version)
    deps = STD + [root / c for c in CRATES.values()]
    output = root / version
    theorem = output.with_suffix(".theorem")
    proof = [*LOGIC, *contracts(deps)]
    elapsed = {}
    elapsed["theorem"] = invoke("theorem", "bench", theorem, *interfaces(deps), *proof,
                                 "--antt", "Lib.antt=tests/native_effects/frames/proofs/Lib.antt",
                                 "--untracked", src)
    elapsed["typing"] = invoke("typing", "bench", output.with_suffix(".typing"), *proof, theorem)
    return elapsed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repos", type=Path, help="parent of rattle-service and rattle-async")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--timing", action="store_true", help="also run the separate baseline codegen benchmark")
    args = parser.parse_args()
    result = {"library_revisions": PINS, "compiler_sha256": hashlib.sha256(COMPILER.read_bytes()).hexdigest(),
              "library": {}, "consumer": {}, "complete": False}
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        snapshot(args.repos, root)
        for package in CRATES:
            print("Checking", package, flush=True)
            report = {"counts": metrics(root / package), "seconds": verify(root, package)}
            result["library"][package] = report
            print(report, flush=True)
            args.output.write_text(json.dumps(result, indent=2) + "\n")
        for version in ("explicit", "scoped"):
            print("Checking consumer", version, flush=True)
            result["consumer"][version] = {"seconds": client(root, version), "counts": compare(root, version)}
        if args.timing:
            from perf import sample
            result["performance_only"] = sample(root, RATTLE, COMPILER, FLAGS)
        result["complete"] = True
        args.output.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
