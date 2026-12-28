#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Publish a native app under the reviewed initial-thread Tap policy."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

from certify import generate_tree

HERE = Path(__file__).resolve().parent
NATIVE = Path("bazel-bin/tests/native_effects")
LIBRARIES = "core os access global alloc heap std".split()
RULE = {"root": "app::main", "operation": "requests::Tap::observe", "maximum": 2}
AUDIT = "note: request proof checked without additional axioms"


def certificate():
    # This projection belongs to the checker. It is never supplied by a caller.
    rows = [line.split("\t") for line in (HERE / "tap.ir").read_text().splitlines()]
    return generate_tree(rows, {"observe": RULE}, verdict=True).encode()


def linux_logic():
    args = (HERE / "tests/logic.args").read_text().splitlines()
    if args[:2] != ["--logic-hashes", "bazel-bin/bazel/logic.hashes"] or args[-2:] != [
        "--checked-logic", "bazel-bin/bazel/checked_logic"
    ]:
        raise ValueError("unexpected library logic configuration")
    return ["--logic-hashes", "bazel-bin/bazel/linux_logic.hashes", *args[2:-2],
            "--logic", "RattleLinuxHost=logic/linux/host/src",
            "--checked-logic", "bazel-bin/bazel/checked_linux_logic"]


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def publish(output, app, adapters, candidate):
    if output.exists() or output.is_symlink():
        raise ValueError("choose an unused output directory")
    proof = certificate()
    if candidate is not None and candidate.read_bytes() != proof:
        raise ValueError("candidate differs from the reviewed initial-thread Tap policy")
    # No passthrough flags, author modules, cache, axiom list or logic selection.
    theorems = [Path(f"bazel-bin/library/{n}/{n}.theorem") for n in LIBRARIES]
    theorems.extend([NATIVE / "requests/requests.theorem", adapters.absolute(), app.absolute()])
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        bundle = Path(tmp) / "checked"
        bundle.mkdir()
        source = bundle / "Lib.antt"
        source.write_bytes(proof + (HERE / "Tap.antt.in").read_bytes())
        binary = bundle / "app"
        command = ["bash", HERE / "verdict.sh", binary, source, "--threads", "2",
                   "--crate-name", "app", *linux_logic(), *theorems]
        result = subprocess.run(command, stderr=subprocess.PIPE)
        log = result.stderr.decode(errors="replace")
        if result.returncode:
            raise ValueError(f"no checked verdict\n{log}")
        if AUDIT not in log.splitlines():
            raise ValueError("compiler did not audit request assumptions")
        if (bundle / "app.axioms").exists():
            raise ValueError("conditional verdict outside this policy")
        (bundle / "audit.log").write_text(log)
        receipt = {**RULE, "scope": "initial thread, excluding handler internals",
                   "meter": "Tree.measured", "entry_id": 12930405624297993497,
                   "trait_id": 8876894317772602466, "slot": 0,
                   "sha256": {p.name: digest(p) for p in [binary, source, Path("build/effects")]}}
        (bundle / "policy.json").write_text(json.dumps(receipt, indent=2) + "\n")
        bundle.rename(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("output", type=Path)
    parser.add_argument("--app", type=Path, default=NATIVE / "app/app.theorem")
    parser.add_argument("--adapters", type=Path, default=NATIVE / "adapters/adapters.theorem")
    parser.add_argument("--candidate", type=Path, help="also require byte-for-byte reproduction")
    args = parser.parse_args()
    try:
        publish(args.output, args.app, args.adapters, args.candidate)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
