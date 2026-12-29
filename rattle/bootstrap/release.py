#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Validate a retained check-composable.sh worktree and its original evidence.

This checks consistency and completeness in a trusted workspace. It neither
replays proofs nor authenticates a directory an adversary can replace.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys

RATTLE = Path(__file__).resolve().parents[1]
BENCH = RATTLE.parent / "docs/effect-design/evidence/composable"
sys.path[:0] = [str(RATTLE / "tests/native_effects"), str(BENCH)]
from measure import PINS
from receipt import summarize

REQUIRED = set("""
tracker semantics allowances enforcement inference resolution frames nesting scoped substitution
resumable correspondence refinement disposal answers storage multishot checkout protocol ledger threaded
admissions rewrites economy permissions workload steady
""".split())
PACKAGES = {"service", "core", "runtime", "kit"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    require(path.is_file() and path.stat().st_size > 0, f"missing or empty {path}")
    h = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def git(folder, *args):
    return subprocess.check_output(["git", "-C", folder, *args], text=True).strip()


def inputs(parent):
    for name, dirs in {"rattle-service": ("service", "examples/toy", "tests/layers"),
                       "rattle-async": ("core", "kit", "runtime", "tests/context")}.items():
        pin = PINS[name]
        repo = parent / name
        require(git(repo, "rev-parse", "--verify", pin + "^{commit}") == pin, f"wrong revision for {name}")
        for directory in dirs:
            require(git(repo, "cat-file", "-t", f"{pin}:{directory}") == "tree", f"missing {directory}")


def commands(project, libraries, *, recorded_output=None):
    # Compare the original argv, including --native and both report links.
    # Keep this deliberately restricted to the runner's literal run statements.
    runner = (RATTLE / "tests/native_effects/check-project.sh").read_text().replace("\\\n", " ")
    expected = {}
    for line in runner.splitlines():
        if line.lstrip().startswith("run "):
            _, name, *args = shlex.split(line)
            require(name not in expected, f"duplicate suite {name}")
            expected[name] = [arg.replace("$dir", "tests/native_effects").replace("$out", str(recorded_output or project))
                              .replace("$libraries", str(libraries)) for arg in args]
    require(REQUIRED <= expected.keys(), "runner missing required suites")
    require((project / "passed").read_text().splitlines() == list(expected), "incomplete or reordered suites")
    actual = (project / "commands").read_text().splitlines()
    for (name, args), command in zip(expected.items(), actual, strict=True):
        require(shlex.split(command) == args, f"unexpected command for {name}")
        require((project / f"{name}.log").stat().st_size, f"empty log for {name}")


def compiler_evidence(folder, tree):
    commands = [shlex.split(s) for s in (folder / "commands").read_text().splitlines()]
    jobs = commands[2][2]
    require(re.fullmatch(r"--jobs=[1-9][0-9]*", jobs), "invalid job count")
    build = ["bazel", "build", jobs, "--define=checked=off"]
    test = ["bazel", "test", jobs, "--define=checked=off"]
    caches = (folder / "caches").read_text().splitlines()
    require(caches and all(Path(p).is_absolute() for p in caches), "missing proof cache list")
    require(commands == [
        ["./bootstrap.sh"], ["diff", "--recursive", "--brief", "build/stage4", "build/stage5"],
        [*test, "//..."], [*test, "//compiler:proved"], [*build, "//compiler:verdicts"],
        [*build, "//compiler/cli/verified"], ["bootstrap/recheck/listing.sh", "build/listing"],
        ["bootstrap/recheck/recheck.sh", "verified", "build/verified", *caches],
    ], "compiler checks were skipped or altered")
    require((folder / "phases").read_text().split() ==
            "bootstrap compare regression proofs verdicts verified listing recheck".split(), "compiler phases incomplete")
    files = ["build/rattle", "build/verified", "build/verified.mir", "build/listing",
             "build/cargo/release/antt", "build/cargo/release/antt-core"]
    sums = {name: digest(tree / name) for name in files}
    for marker, names in (("bootstrap.sha256", files[:1]), ("recheck.sha256", files[1:])):
        require((folder / marker).read_text() == "".join(f"{sums[n]}  {n}\n" for n in names),
                f"wrong compiler digest in {marker}")
    for stage in ("stage4", "stage5"):
        require(digest(tree / "build" / stage / "rattle") == sums["build/rattle"], "optimized compiler mismatch")
    subprocess.run(["diff", "--recursive", "--brief", "build/stage4", "build/stage5"], cwd=tree, check=True)
    for name in ("claim", "final"):
        listing = (folder / "recheck" / f"{name}.listing").read_text()
        require(re.findall(r"^kernel: (.*)$", listing, re.M) == ["new", "proved"] and
                re.search(r"^checked: [1-9]", listing, re.M) and '"Listing.claim" :' in listing,
                f"missing independent checks of {name}")
        require(not re.search(r"^(missing:|not checked)", listing, re.M), "incomplete kernel listing")
    require('"Final.is_proved" :' in listing and
            len(re.findall(r"^-- it rests on .*; axioms: none$", listing, re.M)) == 2,
            "final check does not establish both claims without axioms")
    return sums


def library_evidence(project, compiler):
    hashes = {}
    reports = {}
    for name in ("admissions", "rewrites", "economy", "permissions", "steady"):
        path = project / f"{name}.json"
        hashes[name] = digest(path)
        report = reports[name] = json.loads(path.read_text())
        require(report["compiler_sha256"] == compiler and report["library_revisions"] == PINS,
                f"wrong inputs for {name}")
        if name in ("admissions", "rewrites", "economy"):
            require(report["complete"] is True, f"incomplete {name}")
    base, rewrite, economy, permissions, steady = reports.values()
    require(steady["baseline_sha256"] == hashes["admissions"] and
            economy["reference_sha256"] == hashes["rewrites"], "mismatched report references")
    for lib in (base, rewrite["original"], rewrite["rewritten"], economy):
        require(set(lib["library"]) == PACKAGES, "missing library checks")
        for record in lib["library"].values():
            require(set(record["seconds"]) == {"interface", "contracts", "theorem", "typing"},
                    "missing package proof phases")
    for case in ("explicit", "scoped"):
        require(base["consumer"][case]["counts"]["rejected_permit_reuse"] is True and
                set(base["consumer"][case]["seconds"]) == {"theorem", "typing"} and
                base["performance_only"][case]["allocator_calls"]["admissions"] and
                len(steady["results"][case]["samples"]) == 20, f"missing {case} measurements")
    for case in ("service", "async"):
        for lib in (rewrite["original"], rewrite["rewritten"], economy):
            require(lib["clients"][case]["rejected_reuse"] is True, f"unchecked {case} caller")
        for lib in (rewrite["rewritten"], economy):
            require(lib["clients"][case]["native"]["exit"] == 0, f"failed {case} executable")
    require(set(rewrite["identical_interfaces"]) == PACKAGES, "missing interface comparison")
    result = permissions["result"]
    require(result["theorem"] is True and result["typing"] is True and
            set(result["rejected"]) == {"gate", "request", "task", "context", "guard", "authorize",
                                        "select", "lost_left", "lost_right"}, "missing permission checks")
    workload = (project / "workload.log").read_text()
    require(all(pin in workload for pin in PINS.values()) and "PASS native scoped middleware" in workload,
            "missing pinned native workload")
    return hashes


def inspect(folder):
    compiler = folder / "compiler"
    project = folder / "project"
    tree = compiler / "source/rattle"
    revision = git(tree, "rev-parse", "HEAD")
    require(Path(git(tree, "rev-parse", "--show-toplevel")) == tree.parent,
            "missing isolated source checkout")
    require(revision == git(RATTLE, "rev-parse", "HEAD"), "use the validator from the recorded revision")
    require(not git(tree, "status", "--porcelain", "--untracked-files=all"), "dirty release checkout")
    for name in ("revision", "compiler/revision", "compiler/passed", "project/revision", "project/complete"):
        require((folder / name).read_text() == revision + "\n", f"wrong revision in {name}")
    sums = compiler_evidence(compiler, tree)
    libraries = Path((folder / "libraries").read_text().removesuffix("\n"))
    require(libraries.is_absolute(), "invalid library root")
    commands(project, libraries)
    receipt = summarize(project)
    tools = {"effects": tree / "build/effects", "antt": tree / "build/cargo/release/antt",
             "requests": Path("bazel-bin/compiler/cli/requests/requests"),
             "correspondence": tree / "bazel-bin/tests/native_effects/correspondence/correspondence"}
    lines = (project / "start").read_text().splitlines()[1:]
    for line, (name, path) in zip(lines, tools.items(), strict=True):
        require(line == f"{digest(tree / path)}  {path}", f"tool path or hash mismatch for {name}")
    binary = receipt["tool_sha256"]["effects"]
    require(digest(tree / "bazel-bin/compiler/cli/rattle/rattle.effects_dev") == binary,
            "development compiler changed")
    hashes = library_evidence(project, binary)
    files = ("libraries", "compiler/check.log", "compiler/commands", "compiler/caches",
             "compiler/recheck/claim.listing", "compiler/recheck/final.listing", "compiler/recheck/cut.mir",
             "tools.log", "inputs.log", "project/start", "project/commands")
    return dict(revision=revision, kernels=["new", "proved"], compiler_sha256=sums,
                library_revisions=PINS, reports_sha256=hashes, project=receipt,
                files_sha256={file: digest(folder / file) for file in files})


def validate(folder, record=False):
    manifest = folder / "release.json"
    passed = folder / "checks-passed"
    if record:
        require(not manifest.exists() and not passed.exists(), "release markers already exist")
    data = inspect(folder)
    marker = data["revision"] + "\n"
    encoded = json.dumps(data, sort_keys=True, indent=2) + "\n"
    if record:
        with manifest.open("x") as file:
            file.write(encoded)
        with passed.open("x") as file:
            file.write(marker)
    else:
        require(passed.read_text() == marker, "wrong final marker")
        require(manifest.read_text() == encoded, "evidence changed after validation")
    print(f"Validated retained evidence at {data['revision']} for {len(data['project']['passed'])} suites")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--check-inputs", action="store_true", help="preflight the two pinned repositories")
    options.add_argument("--record", action="store_true", help="publish fresh release markers after the checks")
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    try:
        if args.check_inputs:
            inputs(args.directory)
        else:
            validate(args.directory.resolve(strict=True), args.record)
    except (ValueError, KeyError, IndexError, TypeError, OSError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"release check failed: {exc}\n")


if __name__ == "__main__":
    main()
