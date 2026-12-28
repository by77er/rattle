# SPDX-License-Identifier: Apache-2.0
"""Check answer transformations, cancellation, and exclusive access."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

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


def compile_case(stage, dep, name, source, action):
    app = stage / "app"
    app.mkdir(parents=True, exist_ok=True)
    headers = ["--threads", "1", "--crate-name", "app", "--library-crates", "core"]
    proof = LOGIC.copy()
    for base in (CORE, dep):
        headers += ["--interface", base.with_suffix(".rti"), "--codegen-interface", base.with_suffix(".rtc")]
        proof += ["--contracts", base.with_suffix(".contracts")]
    args = [COMPILER, action, *headers]
    if action == "theorem":
        args += [*proof, "--untracked", "--antt", f"Lib.antt={ROOT}/effects/proofs/Lib.antt"]
    if action == "typing":
        args += proof
        src = app / f"{name}.theorem"
    else:
        src = app / f"{name}.rt"
        src.write_text(source if dep == EFFECTS else Program(source, "app").emit())
    out = app / f"{name}.{action}"
    return subprocess.run([*args, "--output", out, src], cwd=ROOT, text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT), out


MUTATIONS = [
    ("reentry", "mir", "Pick.left() => pick", "Pick.left() => { digits = 0; pick }"),
    ("held", "mir", "Pick.left() => pick", "Pick.left() => { resumed = true; pick }"),
    ("escape", "mir", "let mut resumed = false;", "let a = &stop; let mut resumed = false;"),
    ("inner", "mir", "Err(trace.get())", "Some(trace.get())"),
    ("outer", "mir", "cancel => None", "cancel => Err(0)"),
    ("cancel", "theorem", "resumed.new ≡ resumed.old", "resumed.new ≡ true"),
    ("borrow", "theorem", "(result.now ≡ a.now) ⊎ (result.now ≡ b.now)", "result.now ≡ a.now"),
    ("inspect", "theorem", "result.1 ≡ value.now + 1", "result.1 ≡ value.now + 2"),
    ("lexical", "theorem", "post k true value", "post k false value"),
]

CONFLICT = "mutably borrowed while it is already borrowed"
DIAGNOSTICS = {
    "reentry": (CONFLICT,),
    "held": (CONFLICT,),
    "escape": ("a borrowed value doesn't live long enough",),
    "inner": ("expected `Result<&u8, u8>`, found `Option<u8>`",),
    "outer": ("expected `Option<Result<(&u8, u16), u8>>`, found `Result",),
    "cancel": ("`choose` has goals", "goal await-request-canceled,", "goal await-left-canceled,"),
    "borrow": ("`choose` has goals", "goal returns,", "if-left.value ≡ args.b"),
    "inspect": ("`inspect` has goals", "result.1 ≡ value.now + 2"),
    "lexical": ("`impl-Pick-left` has goals", "post k false value"),
}


def check(stage, native):
    main = HERE / "main.rt"
    suspended = stage / "suspended"
    subprocess.run([sys.executable, "-B", SCOPED / "check.py", "--core", "--suspend",
                    f"app={main}", "-o", suspended, *(["--native"] if native else [])], check=True)
    if native:
        subprocess.run([suspended / "checked/app"], check=True, timeout=15)

    lexical = HERE / "lexical.rt"
    control = stage / "control"
    for action in ("theorem", "typing"):
        result, output = compile_case(control, EFFECTS, "app", lexical.read_text(), action)
        if result.returncode or not output.is_file():
            raise ValueError(f"lexical {action} failed: {result.stdout}")
    if native:
        (control / "effects").symlink_to(EFFECTS.parent, target_is_directory=True)
        scoped.verdict(control, [("effects", None), ("app", lexical)], ["core"])
        subprocess.run([control / "checked/app"], check=True, timeout=15)

    for name, action, before, after in MUTATIONS:
        source = (lexical if name == "lexical" else main).read_text()
        if source.count(before) != 1 or before == after:
            raise ValueError(f"invalid mutation {name}")
        dep = EFFECTS if name == "lexical" else suspended / "resumable/resumable"
        result, output = compile_case(stage / "negative", dep, name, source.replace(before, after), action)
        if (result.returncode != 1 or output.exists() or
                any(msg not in result.stdout for msg in DIAGNOSTICS[name])):
            raise ValueError(f"unexpected {name} verdict: {result.stdout}")
        print(f"PASS rejected {name} during {action}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", action="store_true")
    with TemporaryDirectory() as tmp:
        check(Path(tmp), parser.parse_args().native)
