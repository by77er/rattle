#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Audit a scoped direct-handler bundle against its original source."""

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys

from account import HERE, require, unique, verify

sys.path.insert(0, str(HERE.parents[2] / "compiler/cli/scoped"))
from lower import CLOSE, NAME, lex, path, signature, word


def tokens(nodes):
    for n in nodes:
        yield n.text
        if n.text in CLOSE:
            yield from tokens(n.kids)
            yield CLOSE[n.text]


@dataclass
class Argument:
    key: str
    local: tuple
    row: dict


def certificate(edges):
    keys = {}
    goals = []
    for arg, actual in edges:
        stack = [(k, f"rattle_scope_arg{i}") for i, k in enumerate(sorted(arg.row))]
        stack.extend(arg.local)
        scope = "empty"
        names = dict(stack)
        require(names[arg.key] == actual, f"{arg.key}: expected {names[arg.key]}, got {actual}")
        # Keep every shadowed binding in the kernel's lookup problem.
        variables = [v for k, v in stack]
        for key, name in stack:
            index = keys.setdefault(key, len(keys))
            scope = f"(push {index} {variables.index(name)} {scope})"
        goals.append(f"pass {scope} {keys[arg.key]} {variables.index(actual)}")
    chain = " ∷\n  ".join(goals + ["[]"])
    proof = "more refl (" * len(goals) + "end" + ")" * len(goals)
    return f"""from effects.Routes use Routed, pass, push, empty, more, end
from std.List use [], ◌∷◌
from std.Path use refl
pub checked : Routed (
  {chain})
checked = {proof}
"""


class Audit:
    """Construct a token relation from declarations and direct calls, bottom up."""

    def __init__(self, existential=False):
        self.existential = existential
        self.arities = {}
        self.effects, self.instances, self.rows = {}, {}, {}
        self.edges = []

    def methods(self, nodes, effect, trait):
        for i, n in enumerate(nodes):
            if n.text == "fn":
                method = word(nodes, i + 1)
            if n.text == "(" and word(nodes, i - 2) == "fn":
                params = list(tokens(n.kids))
                if params[:2] != ["&", "self"] and params[:3] != ["&", "mut", "self"]:
                    params = ["&", "self"] + ([","] if params else []) + params
                if effect is not None:
                    effect[method] = params[1] == "mut"
                    # Restrict candidate reconstruction to flat parameter lists.
                    self.arities[trait, method] = params.count(",") + (params[-1] != ",")
                yield "("
                yield from params
                yield ")"
            else:
                yield from tokens([n])

    def scope(self, nodes, local):
        i = 0
        installed = set()
        while i < len(nodes):
            key, j = path(nodes, i)
            require(key not in installed and word(nodes, j) == "=>", "invalid scope")
            require(self.instances.get(key, key) in self.effects, "unknown handler")
            installed.add(key)
            i = j + 1
            while i < len(nodes) and nodes[i].text != ",":
                i += 1
            rhs = list(tokens(nodes[j + 1:i]))
            require(rhs and not {"perform", "handle", "("}.intersection(rhs),
                    "need a passive handler initializer")
            if rhs[0] not in ("&", "mut"):
                rhs = ["&", "("] + rhs + [")"]
            elif rhs[0] == "mut":
                rhs = ["&", "mut", "("] + rhs[1:] + [")"]
            self.counter += 1
            var = f"rattle_scope_{self.counter}"
            local.append((key, var))
            yield from ["let", var, "=", *rhs, ";"]
            i += 1

    def body(self, nodes, local=()):
        def demand(key, mutable):
            if key not in dict(local):
                self.row[key] = mutable or self.row.get(key, False)
            return Argument(key, local, self.row)

        i = 0
        while i < len(nodes):
            n = nodes[i]
            if n.text == "handle":
                require([word(nodes, i+j) for j in (1, 2, 3)] == ["{", "with", "{"],
                        "expected a lexical scope")
                stack = list(local)
                yield "{"
                yield from self.scope(nodes[i+3].kids, stack)
                yield from self.body([nodes[i+1]], tuple(stack))
                yield "}"
                i += 4
            elif n.text == "perform":
                key, j = path(nodes, i+1)
                typ = self.instances.get(key, key)
                op = word(nodes, j+1)
                require(word(nodes, j) == "." and word(nodes, j+2) == "(", "invalid operation")
                self.requests.append(dict(function=self.fn, instance=key,
                                          operation=op, offset=n.start))
                yield from re.split("(::)", typ)
                yield from ["::", op, "(", demand(key, self.effects[typ][op])]
                if nodes[j+2].kids:
                    yield ","
                    yield from self.body(nodes[j+2].kids, local)
                yield ")"
                i = j+3
            elif NAME.fullmatch(n.text):
                target, j = path(nodes, i)
                yield from tokens(nodes[i:j])
                if word(nodes, j) == "(":
                    require(target in self.rows or target in {"Some", "None"},
                            f"unsupported or forward call {target}")
                    yield "("
                    args = nodes[j].kids
                    yield from self.body(args, local)
                    comma = args and args[-1].text != ","
                    for key, mutable in self.rows.get(target, {}).items():
                        if comma:
                            yield ","
                        yield demand(key, mutable)
                        comma = True
                    yield ")"
                    j += 1
                else:
                    require(target not in self.rows, "indirect reference")
                i = j
            else:
                yield n.text
                if n.text in CLOSE:
                    yield from self.body(n.kids, local)
                    yield CLOSE[n.text]
                i += 1

    def allowance(self, params):
        """Reconstruct the existential union directly from the inferred row."""
        yield from ["effects", "{", "λ", "this", "-", "call"]
        yield from ["_"] * (params.count(",") + (params[-1] != ","))
        yield "."
        first = True
        for index, key in enumerate(sorted(self.row)):
            trait = self.instances.get(key, key)
            methods = self.effects[trait]
            for method in sorted(methods):
                if not first:
                    yield "∪"
                first = False
                count = self.arities[trait, method]
                values = [f"v{i}" for i in range(count)]
                for value in values:
                    yield from ["(", "at_some", "_", "(", "λ", value, "."]
                yield from [f"RattleScope{index}", "-", trait, ".", method, "-",
                            "allows", "this", "-", "call", *values]
                yield from [")", ")"] * count
        yield "}"

    def function(self, nodes, i, p, b):
        require(p == i+2 and nodes[b].text == "{", "need a nongeneric free function")
        self.fn, self.row = nodes[i+1].text, {}
        body = list(self.body([nodes[b]]))
        self.rows[self.fn] = dict(sorted(self.row.items()))
        yield "fn"
        yield self.fn
        params = list(tokens(nodes[p].kids))
        if self.row:
            yield "<"
            for k, key in enumerate(sorted(self.row)):
                if k:
                    yield ","
                param = f"RattleScope{k}"
                yield from [param, ":"]
                yield from re.split("(::)", self.instances.get(key, key))
                if params and params[-1] != ",":
                    params.append(",")
                params.extend([f"rattle_scope_arg{k}", ":", "&"])
                if self.row[key]:
                    params.append("mut")
                params.append(param)
            yield ">"
        yield from ["(", *params, ")"]
        yield from tokens(nodes[p+1:b])
        if self.existential and self.row and not any(n.text == "effects" for n in nodes[p+1:b]):
            yield from self.allowance(params)
        yield from body

    def declarations(self, nodes):
        i = 0
        while i < len(nodes):
            t = nodes[i].text
            if t == "fn":
                p, b = signature(nodes, i)
                yield from self.function(nodes, i, p, b)
                i = b+1
            elif t == "instance":
                typ, j = path(nodes, i+3)
                require(word(nodes, i+2) == ":" and word(nodes, j) == ";", "bad instance")
                self.instances[nodes[i+1].text] = typ
                i = j+1
            elif t in ("effect", "handler"):
                ops = None
                if t == "effect":
                    trait = nodes[i+1].text
                    ops = self.effects[trait] = {}
                while nodes[i].text != "{":
                    yield nodes[i].text
                    i += 1
                yield "{"
                yield from self.methods(nodes[i].kids, ops, trait if ops is not None else None)
                yield "}"
                i += 1
            else:
                require(t not in {"use", "mod", "impl", "trait"}, f"unsupported {t}")
                yield from tokens([nodes[i]])
                i += 1

    def check(self, name, original, lowered, summary):
        self.counter, self.requests = 0, []
        expected = list(self.declarations(lex(original)))
        # Tokenize output independently, restricting the audit to plain code.
        require(not any(c in original + lowered for c in ('"', "'", "/*")),
                "strings, lifetimes and block comments are outside this audit")
        actual = re.findall(r"\w+|::|=>|->|\S", re.sub(r"//[^\n]*", "", lowered))
        require(len(expected) == len(actual), "changed token count")
        for pos, (want, got) in enumerate(zip(expected, actual)):
            if isinstance(want, Argument):
                self.edges.append((want, got))
            else:
                require(want == got, f"{name} token {pos}: expected {want}, got {got}")
        require(summary["format"] == "rattle-scoped-1" and summary["crate"] == name,
                "bad crate identity")
        require(not summary["callbacks"], "callbacks outside this audit")
        require(summary["requests"] == self.requests, "request ledger changed")

        def qualify(k):
            return k if "::" in k else name + "::" + k

        for field in ("rows", "instances", "effects"):
            table = getattr(self, field)
            local = {k: table.pop(k) for k in list(table) if "::" not in k}
            require(json.dumps(summary[field], sort_keys=True) == json.dumps(local, sort_keys=True),
                    f"incorrect {field}")
            for key, value in local.items():
                if field == "rows":
                    value = {qualify(k): v for k, v in value.items()}
                if field == "instances":
                    value = qualify(value)
                table[qualify(key)] = value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("inputs", nargs="+")
    parser.add_argument("--emit", type=Path)
    parser.add_argument("--existential", action="store_true",
                        help="require inferred existential unions on unannotated nonempty rows")
    args = parser.parse_args()
    audit = Audit(args.existential)
    for item in args.inputs:
        name, src = item.split("=", 1)
        require(NAME.fullmatch(name), "invalid crate name")
        folder = args.bundle / name
        summary = json.loads((folder/"effects.json").read_text(), object_pairs_hook=unique)
        audit.check(name, Path(src).read_text(), (folder/"src"/Path(src).name).read_text(), summary)
    require(audit.rows[name + "::main"] == {}, "root has residual effects")
    proof = certificate(audit.edges)
    verify(proof)
    if args.emit:
        with args.emit.open("x") as output:
            output.write(proof)
    print(f"checked {len(audit.edges)} handler arguments")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, IndexError, KeyError, OSError, TypeError) as error:
        sys.exit(f"route audit failed: {error}")
