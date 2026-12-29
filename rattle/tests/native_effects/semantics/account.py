#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check bounds on an explicit accounting plan. No Rattle source inference."""

import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent


def require(test, reason):
    if not test:
        raise ValueError(reason)


def unique(pairs):
    fields = {}
    for key, value in pairs:
        require(key not in fields, f"duplicate key {key}")
        fields[key] = value
    return fields


def natural(n):
    require(type(n) is int and 0 <= n and n.bit_length() <= 512, "expected 0..2^512-1")
    return n


@dataclass(frozen=True)
class Node:
    number: int
    term: str
    fees: int
    exits: int

    @property
    def name(self):
        return f"plan{self.number}"


class Projection:
    """One selected operation, projected into the scalar AnTT calculus."""

    def __init__(self, spec, selector):
        self.spec = spec
        self.selector = selector
        self.nodes = {}
        self.functions = {}
        self.path = []
        self.parts = {}
        self.prices = {}

    def node(self, term, fees, exits, *children):
        if term not in self.nodes:
            self.parts[len(self.nodes)] = children
            self.nodes[term] = Node(len(self.nodes), term, natural(fees), natural(exits))
        return self.nodes[term]

    def pay(self, n, copies):
        return self.node(f"pay {n} {copies}", n, copies)

    def seq(self, a, b):
        return self.node(f"append {a.name} {b.name}", a.fees + a.exits * b.fees, a.exits * b.exits, a, b)

    def branch(self, a, b):
        return self.node(f"alternative {a.name} {b.name}", max(a.fees, b.fees), max(a.exits, b.exits), a, b)

    def close(self, a):
        return self.node(f"close {a.name}", a.fees, 1, a)

    def call(self, name):
        require(type(name) is str and name in self.spec["functions"], f"unknown callee {name}")
        if name in self.functions:
            return self.functions[name]
        require(name not in self.path, f"unbounded recursion: {self.path + [name]}")
        self.path.append(name)
        result = self.compile(self.spec["functions"][name])
        self.path.pop()
        self.functions[name] = result
        return result

    def charge(self, name):
        require(name in self.spec["operations"], f"undeclared operation {name}")
        return int(self.selector in (name, name.split("@")[0]))

    def compile(self, code):
        if type(code) is list:
            chain = [self.compile(item) for item in code]
            if not chain:
                return self.pay(0, 1)
            result = chain[0]
            for item in chain[1:]:
                result = self.seq(result, item)
            return result
        require(type(code) is dict, f"expected a plan, got {code}")
        keys = set(code)
        if keys == {"call"}:
            return self.call(code["call"])
        if keys == {"either"}:
            arms = code["either"]
            require(type(arms) is list and len(arms) == 2, "expected two alternatives")
            return self.branch(self.compile(arms[0]), self.compile(arms[1]))
        if keys == {"close"}:
            return self.close(self.compile(code["close"]))
        if keys == {"spawn"}:
            worker = self.close(self.compile(code["spawn"]))
            return worker if self.spec["scope"] == "all" else self.pay(0, 1)
        if keys == {"repeat", "body"}:
            times = code["repeat"]
            if type(times) is str:
                require(times in self.spec["inputs"], f"missing input {times}")
                times = self.spec["inputs"][times]
            require(natural(times) <= 1024, "repeat count exceeds model limit")
            part = self.compile(code["body"])
            result = self.pay(0, 1)
            while times:
                if times & 1:
                    result = self.seq(result, part)
                times //= 2
                if times:
                    part = self.seq(part, part)
            return result
        if keys == {"cancel", "cleanup"}:
            fee = self.pay(self.charge(code["cancel"]), 1)
            cleanup = self.close(self.compile(code["cleanup"]))
            return self.seq(fee, self.seq(cleanup, self.pay(0, 0)))
        if "request" in keys and keys <= {"request", "resumes", "handler"}:
            fee = self.charge(code["request"])
            copies = natural(code.get("resumes", 1))
            if "handler" in keys:
                work = self.close(self.compile(code["handler"]))
                return self.seq(self.pay(fee, 1), self.seq(work, self.pay(0, copies)))
            return self.pay(fee, copies)
        raise ValueError(f"unsupported plan {code}")

    def peak(self, node, tail=0):
        # Evaluate each arm at the same suffix cost. Limit distinct
        # instantiations, since repeated plans can share a large subtree.
        key = node.number, tail
        if key in self.prices:
            return self.prices[key]
        require(len(self.prices) < 100000, "too many suffix instantiations")
        parts = self.parts[node.number]
        if not parts:
            cost = node.fees + node.exits * tail
        elif len(parts) == 1:
            cost = self.peak(parts[0]) + tail
        elif node.term.startswith('alternative '):
            cost = max(self.peak(parts[0], tail), self.peak(parts[1], tail))
        else:
            cost = self.peak(parts[0], self.peak(parts[1], tail))
        self.prices[key] = natural(cost)
        return cost

    def certificate(self, index, cap):
        root = self.call(self.spec["root"])
        require(self.functions.keys() == self.spec["functions"].keys(), "unreachable function")
        charge = root.fees if root.fees <= cap else self.peak(root)
        require(charge <= cap, f"{self.selector} requires bound {charge}, policy allows {cap}")
        proof = 'within' if root.fees <= cap else 'fits_path'
        # User-supplied identifiers never become AnTT syntax.
        lines = [f"mod Bound{index} where"]
        for n in self.nodes.values():
            lines.extend([f"  abbrev pub {n.name} : Plan", f"  {n.name} = {n.term}"])
        lines.extend([
            f"  pub exact : summary {root.name} ≡ ({root.fees}, {root.exits})",
            "  exact = refl",
            f"  pub safe : (n : ℕ) → runs {root.name} zero_end n → n ≤ {cap}",
            f"  safe = {proof} {root.name} {cap} omega",
        ])
        return "\n".join(lines)


def analyze(spec):
    require(type(spec) is dict and set(spec) == {
        "root", "functions", "scope", "limits", "operations", "inputs",
    }, "invalid top-level fields")
    for field in ("functions", "limits", "inputs"):
        require(type(spec[field]) is dict, f"expected object {field}")
    require(spec["scope"] in ("initial", "all"), "unsupported scope")
    for value in spec["inputs"].values():
        natural(value)
    operations = spec["operations"]
    require(type(operations) is list and all(
        type(s) is str and re.fullmatch(r"[\w:.]+(?:@[\w:]+)?", s) for s in operations
    ), "invalid operations")
    require(len(set(operations)) == len(operations), "duplicate operation")
    selectors = set(operations) | {s.split("@")[0] for s in operations}
    require(spec["limits"] and spec["limits"].keys() <= selectors, "missing or unknown limit")
    lines = [
        "from Prim.Native.Nat use ℕ, ◌≤◌",
        "from std.Path use refl, ◌≡◌",
        "from effects.Budget use Plan, alternative, append, close, pay, runs, summary, within, fits_path, zero_end",
    ]
    report = {}
    for index, (selector, cap) in enumerate(spec["limits"].items()):
        model = Projection(spec, selector)
        lines.append(model.certificate(index, natural(cap)))
        report[selector] = {
            name: {"cost": node.fees, "exits": node.exits}
            for name, node in model.functions.items()
        }
        root = model.functions[spec["root"]]
        if root.fees > cap:
            report[selector][spec["root"]]["closed_cost"] = model.peak(root)
    return "\n\n".join(lines) + "\n", report


def verify(certificate, *, statements=()):
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        project = json.loads((HERE / "antt-project.json").read_text())
        project["mounts"] = {k: str((HERE / v).resolve()) for k, v in project["mounts"].items()}
        (folder / "antt-project.json").write_text(json.dumps(project))
        shutil.copytree(HERE / "src", folder / "src")
        with (folder / "src/Lib.antt").open("a") as root:
            root.write("pub mod Policy\n")
        (folder / "src/Policy.antt").write_text(certificate)
        antt = os.getenv("ANTT", HERE / "../../../build/antt")
        cache = folder / "cache"
        flags = [] if statements else ["--no-cache"]
        subprocess.run([antt, "check", "-j", "2", *flags, folder / "src"], check=True,
                       env=dict(os.environ, ANTT_CACHE_DIR=str(cache)), stdout=sys.stderr)
        if statements:
            require(len(set(statements)) == len(statements), "duplicate kernel claim")
            checker = os.getenv("ANTT_CORE", HERE / "../../../build/cargo/release/antt-core")
            result = subprocess.check_output([
                checker, "--kernel", "both", "--hashes", "--allow-native-ext", "nat",
                *(item for key in statements for item in ("--show", key)), cache], text=True)
            lines = result.splitlines()
            require({"kernel: new", "kernel: proved", "passed"} <= set(lines)
                    and sum(line.endswith("axioms: none") for line in lines) == len(statements)
                    and not re.search("not checked: [1-9]", result), "incomplete kernel pass")
            for line in lines:
                if line.startswith(("kernel:", "checked:", "-- content hash of the statement of ",
                                    "-- it rests on ", "passed")):
                    print(line)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--emit", type=Path, help="save checked Policy.antt to a new file")
    args = parser.parse_args()
    try:
        certificate, report = analyze(json.loads(args.plan.read_text(), object_pairs_hook=unique))
        verify(certificate)
        if args.emit:
            with args.emit.open("x") as out:
                out.write(certificate)
        print(json.dumps(report, indent=2))
    except (ValueError, OSError, RecursionError, subprocess.CalledProcessError) as exc:
        sys.exit(f"accounting refused: {exc}")


if __name__ == "__main__":
    main()
