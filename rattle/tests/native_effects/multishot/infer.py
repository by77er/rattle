# SPDX-License-Identifier: Apache-2.0
"""Select how to call a bounded synchronous suffix, using compiler capture checks."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "compiler/cli/scoped"))
from lower import lex, word


def markers(nodes):
    for i, node in enumerate(nodes):
        if node.text == "branches" and word(nodes, i + 1) == "!":
            if word(nodes, i + 2) != "{":
                raise ValueError("expected a branches! block")
            block = nodes[i + 2].kids
            mode = word(block, 0)
            if mode == "independent":
                raise ValueError("independent replay requires evidence of disjoint state")
            if mode not in ("shared", "sequential", "infer") or word(block, 1) != "let":
                raise ValueError("expected shared, sequential or infer before let")
            if mode == "infer":
                yield block[0]
        yield from markers(node.kids)


def infer(source, check_mir):
    """Check one complete program per attempted upgrade from FnMut to Fn."""
    sites = list(markers(lex(source)))
    modes = ["sequential"] * len(sites)

    def render():
        text = source
        for site, mode in reversed(list(zip(sites, modes, strict=True))):
            text = text[:site.start] + mode + text[site.end:]
        return text

    # The lower bound for a pair is two sequential calls. An FnOnce capture
    # cannot silently become a one-branch computation.
    result = check_mir(render())
    if result.returncode:
        raise ValueError(result.stdout)
    for i in range(len(sites)):
        modes[i] = "shared"
        trial = check_mir(render())
        if trial.returncode:
            errors = [s for s in trial.stdout.splitlines() if s.startswith("error:")]
            if trial.returncode != 1 or errors != ["error: this closure changes what it captures, so it isn't `Fn`"]:
                raise ValueError(trial.stdout)
            modes[i] = "sequential"
    return render(), [(source.count("\n", 0, site.start) + 1, mode)
                      for site, mode in zip(sites, modes, strict=True)]
