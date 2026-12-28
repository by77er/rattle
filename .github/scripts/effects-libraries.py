#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Fetch only the public commits read by the composable library benchmarks."""
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "docs/effect-design/evidence/composable"))
from measure import PINS


def fetch(parent):
    if set(PINS) != {"rattle-async", "rattle-service"}:
        raise ValueError("unexpected comparison repositories")
    parent.mkdir()
    for name, revision in PINS.items():
        if not re.fullmatch("[0-9a-f]{40}", revision):
            raise ValueError(f"{name} must use a full commit ID")
        # The drivers use git archive at the pinned commit. No worktree is needed.
        target = parent / name
        subprocess.run(["git", "init", "-q", "--bare", target], check=True)
        git = ["git", "-C", target]
        subprocess.run([*git, "fetch", "--quiet", "--depth=1", "--no-tags",
                        f"https://github.com/by77er/{name}.git", revision], check=True)
        actual = subprocess.check_output([*git, "rev-parse", "FETCH_HEAD^{commit}"], text=True).strip()
        if actual != revision:
            raise ValueError(f"{name} fetched {actual}, expected {revision}")
        print(name, revision, flush=True)


if __name__ == "__main__":
    fetch(Path(sys.argv[1]))
