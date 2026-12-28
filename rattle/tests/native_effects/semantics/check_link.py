#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Change a handler local in the projection while retaining the original theorem."""
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "compiler/cli/requests"))
from calls import checks
from enforce import build, HERE, linux_logic


def check(bundle, work):
    rows, theorems = build(work, [("provider", bundle/"provider/src/provider.rt"),
                                  ("app", bundle/"app/src/client.rt")], ["core"])
    proof = (bundle/"checked/Lib.antt").read_text()
    original = checks(rows)
    assert proof.count(original) == 1
    requests = [row for row in rows if row[0] == "flow" and row[3].startswith("request ")]
    [edge] = requests
    assert edge[3].endswith(" v1 v0")
    edge[3] = edge[3][:-6] + " v0 v1"
    changed = checks(rows)
    assert changed != original
    module = work/"Lib.antt"
    module.write_text(proof.replace(original, changed))
    binary = work/"rejected"
    result = subprocess.run(["bash", HERE/"verdict.sh", binary, module,
                             "--threads", "2", "--crate-name", "app",
                             *linux_logic(), *theorems], stderr=subprocess.PIPE, text=True)
    if result.returncode == 0 or binary.exists() or f"linked_calls (executable_program.functions {edge[1]})" not in result.stderr:
        raise RuntimeError("expected failure at the altered call proof: " + result.stderr[-1300:])
    print("PASS rejected swapped argument and handler in linked MIR certificate")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(sys.argv[1]), Path(tmp))
