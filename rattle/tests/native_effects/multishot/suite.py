# SPDX-License-Identifier: Apache-2.0
"""Infer lexical invocation modes and check the resulting application."""
import argparse
from pathlib import Path
import os
import subprocess
import sys
from tempfile import TemporaryDirectory

from cases import negatives
from infer import ROOT, infer
from combined import Program
import check as scoped
import frames
import resolution

HERE = Path(__file__).resolve().parent
CORE = ROOT / "bazel-bin/library/core/core"
EFFECTS = ROOT / "bazel-bin/effects/effects"
RUNTIME = ROOT / "effects/resumable"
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


def runtime(stage):
    base = stage / "resumable/resumable"
    base.parent.mkdir()
    source = RUNTIME / "src/lib.rt"
    headers, proof = flags("resumable", [CORE])
    command("interface", headers, "--output", base.with_suffix(".rti"),
            "--codegen-output", base.with_suffix(".rtc"), source)
    command("contracts", headers, *proof, "--untracked", "--output", base.with_suffix(".contracts"), source)
    command("theorem", headers, *proof, "--contracts", base.with_suffix(".contracts"), "--untracked",
            "--antt", f"Lib.antt={RUNTIME}/proofs/Lib.antt",
            "--antt", f"Invariants.antt={RUNTIME}/proofs/Invariants.antt",
            "--output", base.with_suffix(".theorem"), source)
    command("typing", headers, *proof, "--output", base.with_suffix(".typing"), base.with_suffix(".theorem"))
    resolution.extract(ROOT, headers, source, stage / "runtime.ir")


class App:
    def __init__(self, stage):
        self.stage = stage
        (stage / "app").mkdir()
        self.headers, self.proof = flags("app", [CORE, EFFECTS, stage / "resumable/resumable"])
        self.lexical = (HERE / "lexical.rt").read_text()
        self.src = stage / "app/app.rt"

    def lower(self, source):
        program = Program(source, "app")
        self.src.write_text(program.emit() + "\n" + self.lexical)
        return program

    def mir(self, source):
        self.lower(source)
        return command("mir", self.headers, "--output", self.stage / "app.mir", self.src, capture=True)

    def theorem(self, source, name):
        self.lower(source)
        return command("theorem", self.headers, *self.proof, "--untracked",
                       "--antt", f"Lib.antt={ROOT}/effects/proofs/Lib.antt",
                       "--output", self.stage / "app" / f"{name}.theorem", self.src, capture=True)

    def verify(self, source, native):
        program = self.lower(source)
        result = self.theorem(source, "app")
        if result.returncode:
            sys.exit(result.stdout)
        command("typing", self.headers, *self.proof, "--output", self.stage / "app/app.typing",
                self.stage / "app/app.theorem")
        resolution.extract(ROOT, self.headers, self.src, self.stage / "app.ir")
        frames.audit(self.stage, [program], [self.stage / "runtime.ir", self.stage / "app.ir"])
        print("PASS application theorem, typing and suspension routes", flush=True)
        if native:
            # The verdict driver looks up each theorem in its crate directory.
            (self.stage / "effects").symlink_to(EFFECTS.parent, target_is_directory=True)
            scoped.verdict(self.stage, [("effects", None), ("resumable", None), ("app", self.src)], ["core"])
            subprocess.run([self.stage / "checked/app"], check=True, timeout=15)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        stage = Path(tmp)
        runtime(stage)
        app = App(stage)
        source = (HERE / "main.rt").read_text()
        selected, sites = infer(source, app.mir)
        print("Inferred", sites, flush=True)
        expected = ["shared", "sequential", "sequential", "shared", "sequential"]
        if [mode for _, mode in sites] != expected:
            sys.exit(f"expected {expected}")
        app.verify(selected, args.native)
        negatives(app, source, selected)


if __name__ == "__main__":
    main()
