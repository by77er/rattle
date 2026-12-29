# SPDX-License-Identifier: Apache-2.0
"""Infer Fn or FnMut for two serial calls after a single reply.

Only invocation access is inferred. Shared captures can still have interior
mutability. Closure preconditions, effects and cleanup need the usual proof.
"""
import json
import subprocess
import tempfile
from pathlib import Path

from combined import Program
from lower import Diagnostic, NAME, lex, word


def tokens(nodes):
    for node in nodes:
        yield node.text
        yield from tokens(node.kids)


def markers(nodes, imported, wrapped=False):
    for i, node in enumerate(nodes):
        if node.text == "branches" and word(nodes, i + 1) == "!" and word(nodes, i + 2) == "{":
            block = nodes[i + 2].kids
            mode = word(block, 0)
            if mode == "independent":
                raise Diagnostic("independent replay requires evidence of disjoint state")
            if mode == "infer":
                if wrapped:
                    raise Diagnostic("inferred branches cannot appear inside a macro argument")
                qualified = word(nodes, i - 1) == "::"
                if ((qualified and (word(nodes, i - 2) != "resumable" or word(nodes, i - 3) == "::"))
                        or (not qualified and not imported)):
                    raise Diagnostic("use resumable::branches for inferred suffixes")
                if word(block, 1) != "let":
                    raise Diagnostic("expected infer let in branches!")
                yield block[0]
        macro = word(nodes, i - 1) == "!" and NAME.fullmatch(word(nodes, i - 2))
        yield from markers(node.kids, imported, wrapped or bool(macro))


def infer(source, check_mir):
    """Try one shared upgrade per site with all other captures in place."""
    nodes = lex(source)
    imported = any([word(nodes, i + j) for j in range(5)] == ["use", "resumable", "::", "branches", ";"]
                   for i in range(len(nodes)))
    sites = list(markers(nodes, imported))
    if not sites:
        return source, []
    if {"macro_rules", "macro", "mod"}.intersection(tokens(nodes)):
        raise Diagnostic("inferred branches require a flat crate without local macros")
    modes = ["sequential"] * len(sites)

    def render():
        text = source
        for site, mode in reversed(list(zip(sites, modes, strict=True))):
            text = text[:site.start] + mode + text[site.end:]
        return text

    # An FnOnce capture cannot silently turn into a one-branch computation.
    result = check_mir(render())
    if result.returncode:
        raise Diagnostic(result.stdout)
    for i in range(len(sites)):
        modes[i] = "shared"
        trial = check_mir(render())
        if trial.returncode:
            errors = [s for s in trial.stdout.splitlines() if s.startswith("error:")]
            if trial.returncode != 1 or errors != ["error: this closure changes what it captures, so it isn't `Fn`"]:
                raise Diagnostic(trial.stdout)
            modes[i] = "sequential"
    report = [dict(line=source.count("\n", 0, site.start) + 1, offset=site.start, mode=mode)
              for site, mode in zip(sites, modes, strict=True)]
    return render(), report


def elaborate(root, compiler, common, src, program, dependencies):
    """Use the already validated source snapshot, including for --dep.

    The original frontend summary remains bound to the input text. Only
    the staged source passed to interface/proof/typing/MIR checks changes.
    """
    original = program.direct.source
    name = program.direct.crate
    summaries = [p.summary() for p in dependencies]

    def lower(candidate):
        return Program(candidate, name, summaries).emit()

    with tempfile.TemporaryDirectory(dir=src.parent.parent) as tmp:
        def check_mir(candidate):
            src.write_text(lower(candidate))
            return subprocess.run([compiler, "mir", *common, "--output", Path(tmp) / "trial.mir", src],
                                  cwd=root, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

        selected, report = infer(original, check_mir)
        if report:
            final = Program(selected, name, summaries)
            # Inference changes the lengths of markers before later
            # installations. Keep original source positions while using
            # the byte offsets of the file actually sent to the compiler.
            for old, new in zip(program.direct.routes, final.direct.routes, strict=True):
                for key in ('binding_byte', 'direct_binding_byte'):
                    if key in new:
                        old[key] = new[key]
                if old != dict(new, offset=old['offset']):
                    raise Diagnostic('branch inference changed a direct receiver')
            program.suspended, program.code = final.suspended, final.code
            src.write_text(final.emit())
            (src.parent.parent / "branches.json").write_text(json.dumps(report, indent=2) + "\n")
