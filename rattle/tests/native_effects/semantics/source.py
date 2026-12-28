#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Infer request bounds from the scoped frontend's structured direct calls."""

import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from account import HERE, Projection, require, verify

sys.path.insert(0, str(HERE.parents[2] / "compiler/cli/scoped"))
from lower import NAME, Program, word
from resolution import qualified as resolved_path


def qualified(program, name):
    return resolved_path(program.crate, name)


def operation(program, site):
    typ = program.instances.get(site.target, site.target)
    name = qualified(program, typ) + "::" + site.operation
    if site.target != typ:
        name += "@" + qualified(program, site.target)
    return name


def actions(program, function):
    """Preserve argument order and adjacent mutually exclusive blocks.

    Every site is optional, overapproximating early returns and short circuits.
    """
    sites = {s.node.start: s for s in function.sites}
    seen = set()

    def group(nodes):
        code = []
        pending_if = False
        i = 0
        while i < len(nodes):
            item = nodes[i]
            token = item.text
            prev = word(nodes, i - 1)
            site = sites.get(item.start)
            if token == "if":
                pending_if = True
            elif site:
                if site.callback_end is not None:
                    program.fail(item, "unsupported callback in accounting")
                seen.add(item.start)
                while i < len(nodes) and nodes[i] is not site.args:
                    i += 1
                if i == len(nodes):
                    program.fail(item, "unsupported site outside its argument group")
                code.extend(group(site.args.kids))
                if site.operation:
                    action = {"request": operation(program, site)}
                else:
                    action = {"call": qualified(program, site.target)}
                code.append({"either": [action, []]})
            elif token in ("loop", "for", "while", "await", "async", "yield", "fn", "perform"):
                program.fail(item, f"unsupported site in direct accounting: {token}")
            elif token == "|":
                if word(nodes, i + 1) != "|" or prev in ("", "=", ",", ";", "move", "return"):
                    program.fail(item, "unsupported closure in accounting")
                i += 1
            elif token == "!" and NAME.fullmatch(prev) and word(nodes, i + 1) in ("(", "[", "{"):
                if prev != "prove":
                    program.fail(item, "unsupported macro in accounting")
                i += 1
            elif token == "(" and (
                NAME.fullmatch(prev) and prev not in ("Some", "Ok", "Err", "if", "return", "match", "let", "else")
                or prev in ("(", "[", ">", "}")
            ):
                program.fail(item, "unsupported indirect or external call in accounting")
            elif pending_if and token == "{" and word(nodes, i + 1) == "else" and word(nodes, i + 2) == "{":
                code.append({"either": [group(item.kids), group(nodes[i + 2].kids)]})
                i += 2
            elif item.kids:
                code.extend(group(item.kids))
            if token in (";", "{"):
                pending_if = False
            i += 1
        return code

    result = group(function.body.kids)
    require(seen == sites.keys(), f"unaccounted site in {function.name}")
    return result


def extract(crates):
    summaries, functions, ops, locations = [], {}, set(), []
    require(crates, "no crates")
    for name, source in crates:
        require(NAME.fullmatch(name) and name not in {s["crate"] for s in summaries},
                f"invalid or duplicate crate {name}")
        program = Program(source, name, summaries)
        program.emit()
        summaries.append(program.summary())
        for function in program.functions.values():
            path = qualified(program, function.name)
            functions[path] = actions(program, function)
            for site in function.sites:
                if site.operation:
                    op = operation(program, site)
                    ops.add(op)
                    locations.append({"function": path, "operation": op,
                                      "line": source.count("\n", 0, site.node.start) + 1})
    require(ops, "no request sites")
    return {
        "scope": "initial", "root": name + "::main", "functions": functions, "inputs": {},
        "operations": sorted(ops), "limits": {},
    }, locations


def declarations(spec, order, exports):
    """One theorem per selector, independent of the summary calculation."""
    constructors = {op: f"event{i}" for i, op in enumerate(spec["operations"])}
    lines = [
        "from Prim.Native.Nat use ℕ, ◌≤◌",
        "from std.List use List",
        "from std.Path use refl",
        "from effects.Trees use Tree, cost",
        "from effects.Budget use Covers, count",
        "from effects.Source use Code, Executes, certified, chain, either, exported, perform, pure",
        "",
        "pub data Event : Type 0 where",
        *(f"  {ctor} : Event" for ctor in constructors.values()),
        "",
    ]
    ids = {}

    def render(code):
        if type(code) is list:
            expr = "pure"
            for child in reversed(code):
                expr = f"(chain {render(child)} {expr})"
            return expr
        if "call" in code:
            return ids[code["call"]]
        if "either" in code:
            a, b = code["either"]
            return f"(either {render(a)} {render(b)})"
        return f"(perform {constructors[code['request']]})"

    for i, name in enumerate(order):
        ids[name] = f"body{i}"
        lines.extend([f"abbrev pub body{i} : Code Event",
                      f"body{i} = {render(spec['functions'][name])}", ""])
    root = ids[spec["root"]]
    for i, (selector, bound) in enumerate(spec["limits"].items()):
        lines.append(f"abbrev pub price{i} : Event → ℕ")
        for op, ctor in constructors.items():
            lines.append(f"price{i} {ctor} = {int(selector in (op, op.split('@')[0]))}")
        for j, name in enumerate(order):
            entry = exports[name][selector]
            claim = f"({entry['cost']}, {entry['exits']})"
            symbol = f"summary{i}_{j}"
            entry['theorem'] = symbol
            lines.extend([
                "",
                f"pub {symbol} : {{I : Type 0}} (label : I → Event) {{R : I → Type 0}} →",
                "    (replies : (e : I) → List (R e)) →",
                "    ((e : I) → count (replies e) ≤ 1) →",
                f"    {{A : Type 0}} (t : Tree I R A) → Executes label R {ids[name]} A t →",
                f"    Covers replies (λ e. price{i} (label e)) t {claim}",
                f"{symbol} label replies once = exported price{i} (λ _. 1) label replies once {ids[name]} {claim} refl",
            ])
        lines.extend([
            "",
            f"pub direct{i} : {{I : Type 0}} (label : I → Event) {{R : I → Type 0}} →",
            "    (replies : (e : I) → List (R e)) →",
            "    ((e : I) → count (replies e) ≤ 1) →",
            f"    {{A : Type 0}} (t : Tree I R A) → Executes label R {root} A t →",
            f"    cost replies (λ e. price{i} (label e)) (λ _. 0) t ≤ {bound}",
            f"direct{i} label replies once = certified price{i} (λ _. 1) label replies once {root} {bound} omega",
            "",
        ])
    return "\n".join(lines)


def infer(crates, *, exports=None):
    if exports is None:
        exports = {}
    spec, locations = extract(crates)
    ops = set(spec["operations"])
    for key in sorted({op.split("@")[0] for op in ops} | ops):
        model = Projection(spec, key)
        spec["limits"][key] = model.call(spec["root"]).fees
        for name, node in model.functions.items():
            exports.setdefault(name, {})[key] = dict(cost=node.fees, exits=node.exits)
    require(model.functions.keys() == spec["functions"].keys(), "unreachable function")
    policy = {"scope": spec["scope"], "root": spec["root"],
              "limits": {key: cap for key, cap in spec["limits"].items() if "@" not in key}}
    return spec, locations, policy, declarations(spec, model.functions, exports)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("crates", nargs="+", help="crate=source, dependencies first")
    parser.add_argument("-o", "--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        crates = []
        for item in args.crates:
            name, sep, path = item.partition("=")
            require(sep, "expected crate=source")
            crates.append((name, Path(path).read_text()))
        require(not args.output.exists() and not args.output.is_symlink(), "choose a fresh directory")
        exports = {}
        spec, locations, policy, certificate = infer(crates, exports=exports)
        verify(certificate)
        with tempfile.TemporaryDirectory(dir=args.output.parent) as tmp:
            stage = Path(tmp) / "out"
            stage.mkdir()
            (stage / "Policy.antt").write_text(certificate)
            for name, value in [("plan", spec), ("policy", policy), ("sites", locations),
                                ("summaries", exports)]:
                (stage / (name + ".json")).write_text(json.dumps(value, indent=2) + "\n")
            stage.rename(args.output)
        print(json.dumps(policy))
    except (ValueError, OSError, RecursionError, subprocess.CalledProcessError) as error:
        sys.exit(f"source accounting refused: {error}")


if __name__ == "__main__":
    main()
