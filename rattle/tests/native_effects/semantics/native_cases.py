#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Expose nonzero byte results to compare the checked executables with the model."""
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory
import sys

HERE = Path(__file__).resolve().parent


def probes():
    clock = (HERE.parent / "scoped/clock.rt").read_text()
    header, _, _ = clock.partition("fn main()")
    yield "clock", [], header + """fn main() -> u8 {
    handle {
        let first = read();
        let middle = handle { read() } with { Clock => Fixed { value: 5 } };
        let last = read();
        let total = first as u16 + middle as u16 + last as u16;
        if total > 255 { 0 } else { total as u8 }
    } with { Clock => Fixed { value: 20 } }
}
"""
    mixed = (HERE.parent / "scoped/mixed.rt").read_text()
    before, sep, after = mixed.partition("Some(42) => 0,")
    if not sep:
        raise ValueError("mixed result adapter no longer applies")
    yield "mixed", ["--suspend"], before + "Some(value) => if value > 255 { 0 } else { value as u8 }," + after


def execute():
    for name, flags, source in probes():
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "main.rt"
            path.write_text(source)
            out = Path(tmp) / "bundle"
            run([sys.executable, "-B", HERE.parents[2] / "compiler/cli/scoped/check.py",
                 "--core", "--native", *flags, f"app={path}", "-o", out], check=True)
            yield name, run([out / "checked/app"]).returncode


if __name__ == "__main__":
    from corpus import CASES
    for name, observed in execute():
        expected = CASES[name]().run()
        if observed != expected:
            sys.exit(f"{name}: native result {observed}, interpreter returned {expected}")
        print(f"PASS {name} returned {observed} in both interpreter and native executable",
              flush=True)
