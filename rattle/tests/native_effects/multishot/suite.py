# SPDX-License-Identifier: Apache-2.0
"""Infer lexical invocation modes and check the resulting application."""
import argparse
import json
from pathlib import Path
import os
import subprocess
import sys
from tempfile import TemporaryDirectory

from cases import negatives

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
SCOPED = ROOT / "compiler/cli/scoped"
sys.path.insert(0, str(SCOPED))
from combined import Program
import check as scoped
CORE = ROOT / "bazel-bin/library/core/core"
EFFECTS = ROOT / "bazel-bin/effects/effects"
COMPILER = os.environ.get("RATTLE", "build/effects")
LOGIC = (ROOT / "compiler/cli/requests/tests/logic.args").read_text().splitlines()


def command(action, flags, *args, capture=False):
    return subprocess.run([COMPILER, action, *flags, *args], cwd=ROOT, check=not capture,
                          text=True, stdout=subprocess.PIPE if capture else None,
                          stderr=subprocess.STDOUT if capture else None)


def flags(name, dependencies):
    headers = ["--threads", "1", "--crate-name", name, "--library-crates", "core"]
    proof = LOGIC.copy()
    for base in dependencies:
        headers += ["--interface", base.with_suffix(".rti"), "--codegen-interface", base.with_suffix(".rtc")]
        proof += ["--contracts", base.with_suffix(".contracts")]
    return headers, proof


def lexical_control(stage, native):
    headers, proof = flags("app", [CORE, EFFECTS])
    (stage / "app").mkdir(parents=True)
    base = stage / "app/app"
    source = HERE / "lexical.rt"
    command("theorem", headers, *proof, "--untracked",
            "--antt", f"Lib.antt={ROOT}/effects/proofs/Lib.antt",
            "--output", base.with_suffix(".theorem"), source)
    command("typing", headers, *proof, "--output", base.with_suffix(".typing"), base.with_suffix(".theorem"))
    if native:
        (stage / "effects").symlink_to(EFFECTS.parent, target_is_directory=True)
        scoped.verdict(stage, [("effects", None), ("app", source)], ["core"])
        subprocess.run([stage / "checked/app"], check=True, timeout=15)


class App:
    def __init__(self, stage, bundle):
        self.stage = stage
        (stage / "app").mkdir(parents=True)
        self.headers, self.proof = flags("app", [CORE, bundle / "resumable/resumable"])
        self.src = stage / "app/app.rt"

    def lower(self, source):
        program = Program(source, "app")
        self.src.write_text(program.emit())

    def mir(self, source):
        self.lower(source)
        return command("mir", self.headers, "--output", self.stage / "app.mir", self.src, capture=True)

    def theorem(self, source, name):
        self.lower(source)
        return command("theorem", self.headers, *self.proof, "--untracked",
                       "--antt", f"Lib.antt={ROOT}/effects/proofs/Lib.antt",
                       "--output", self.stage / "app" / f"{name}.theorem", self.src, capture=True)


def driver(stage, native):
    source = HERE / "main.rt"
    bundle = stage / "verified"
    args = [sys.executable, "-B", SCOPED / "check.py", "--core", "--suspend", "--infer-branches"]
    subprocess.run([*args, f"app={source}", "-o", bundle, *(["--native"] if native else [])], check=True)
    if native:
        subprocess.run([bundle / "checked/app"], check=True, timeout=15)
    app = bundle / "app"
    report = json.loads((app / "branches.json").read_text())
    expected = ["shared", "sequential", "sequential", "shared", "sequential"]
    if [site["mode"] for site in report] != expected:
        raise ValueError(f"unexpected invocation modes: {report}")
    original = selected = source.read_text()
    for site in reversed(report):
        pos = site["offset"]
        if original[pos:pos + 5] != "infer" or original.count("\n", 0, pos) + 1 != site["line"]:
            raise ValueError(f"unexpected marker position: {site}")
        selected = selected[:pos] + site["mode"] + selected[pos + 5:]
    if (app / "src/main.rt").read_text() != Program(selected, "app").emit():
        raise ValueError("published code disagrees with selected invocation modes")
    if not json.loads((app / "frames.json").read_text())["edges"]:
        raise ValueError("missing suspension audit")
    print("PASS inferred and checked", expected, flush=True)

    # Changing an authored marker invalidates the original export, even
    # when the two versions would produce the very same lowered program.
    edited = stage / "changed.rt"
    edited.write_text(original.replace("infer let", "shared let", 1))
    out = stage / "stale"
    result = subprocess.run([*args, "--dep", "app", edited, app / "effects.json",
                             f"other={source}", "-o", out], text=True, capture_output=True)
    if result.returncode != 1 or out.exists() or "stale or altered scoped export for app" not in result.stderr:
        raise ValueError(f"unexpected stale dependency verdict: {result.stderr}")
    print("PASS rejected stale invocation mode export", flush=True)
    return bundle, original, selected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", action="store_true")
    args = parser.parse_args()
    subprocess.run([sys.executable, "-B", SCOPED / "test_replay.py"], check=True)
    with TemporaryDirectory() as tmp:
        stage = Path(tmp)
        bundle, source, selected = driver(stage, args.native)
        lexical_control(stage / "lexical", args.native)
        negatives(App(stage / "mutations", bundle), source, selected)


if __name__ == "__main__":
    main()
