# SPDX-License-Identifier: Apache-2.0
"""Path diagnostics for requests in a resolved function body."""
import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass, field
import json
from pathlib import Path


class Incomplete(Exception):
    pass


@dataclass
class State:
    # A value denotes an observed branch input or a call result, not the
    # current contents of a mutable field. No heap equality is inferred.
    values: dict
    memory: dict = field(default_factory=dict)
    facts: dict = field(default_factory=dict)
    calls: Counter = field(default_factory=Counter)
    count: int = 0

    def fork(self):
        return State(self.values.copy(), self.memory.copy(), self.facts.copy(),
                     self.calls.copy(), self.count)

    def value(self, ref):
        if ref in ("0", "1"):
            return ref
        base, _, suffix = ref.partition(".")
        name = self.values.get(base, "?")
        return name + "." + suffix if suffix and name != "?" else name


class Program:
    def __init__(self, file):
        self.names = {}
        self.labels = defaultdict(dict)
        self.impls = defaultdict(set)
        self.bodies = defaultdict(dict)
        self.operations = set()
        for line in file.read_text().splitlines():
            kind, owner, *parts = line.split("\t")
            if kind == "op":
                self.operations.add(owner)
            elif kind in ("local", "local_impl", "local_type"):
                continue
            elif kind == "fn":
                self.names[owner] = parts[0]
            elif kind == "impl":
                self.impls[owner].add(parts[0])
            elif kind == "arg":
                self.labels[owner]["v" + parts[0]] = parts[1]
            elif kind == "flow":
                key, instruction = parts
                if instruction == "body":
                    if key in self.bodies[owner]:
                        raise ValueError("duplicate body")
                    self.bodies[owner][key] = []
                else:
                    self.bodies[owner][key].append(instruction.split())
            else:
                raise ValueError("unknown record " + kind)

    def relevant(self, operation):
        # Follow local helper calls backwards from the chosen operation.
        # Calls with no body in this file are endpoints, as is trait dispatch.
        callers = defaultdict(set)
        needed = set()
        for owner, blocks in self.bodies.items():
            for body in blocks.values():
                for op, *args in body:
                    if op == "request" and args[1] in (operation, "?"):
                        needed.add(owner)
                    if op == "call":
                        target = args[1]
                        if self.impls[target]:
                            if operation in self.impls[target] or "?" in self.impls[target]:
                                needed.add(owner)
                        else:
                            callers[target].add(owner)
                    if op == "opaque":
                        needed.add(owner)
        todo = list(needed)
        while todo:
            for caller in callers[todo.pop()] - needed:
                needed.add(caller)
                todo.append(caller)
        return needed

    def check(self, root, operation, maximum=1, requires=None, via=None):
        owners = [k for k, v in self.names.items() if root == v]
        if len(owners) != 1 or operation not in self.operations or operation == "?":
            raise Incomplete("unknown root or operation")
        if type(maximum) is not int or maximum < 0:
            raise ValueError("maximum must be a non-negative integer")
        owner = owners[0]
        needed = self.relevant(operation)
        names = dict(self.labels[owner])
        # Stack frames hold the next instruction and whether an exit counts
        # this frame as a block. A branch returns to the enclosing sequence.
        pending = [(owner, [("0", 0, False)], State(names), [])]
        peak = 0
        issues = set()
        steps = 0
        origins = set()
        while pending:
            node, stack, s, saved = pending.pop()
            while stack or saved:
                if not stack:
                    node, stack, s.values, s.memory = saved.pop()
                    continue
                code = self.bodies[node]
                steps += 1
                if steps > 50000:
                    raise Incomplete("path exploration limit")
                block, pc, label = stack.pop()
                if block not in code:
                    raise Incomplete("missing flow")
                if pc == len(code[block]):
                    continue
                stack.append((block, pc + 1, label))
                op, *a = code[block][pc]
                if op == "return":
                    stack.clear()
                    continue
                if op == "stop":
                    break
                if op == "exit":
                    depth = int(a[0])
                    while stack and depth >= 0:
                        if stack.pop()[2]:
                            depth -= 1
                    if depth >= 0:
                        raise Incomplete("unresolved exit")
                elif op in ("storage", "block"):
                    if op == "storage":
                        s.values.pop(a[0], None)
                        s.memory.pop(a[0], None)
                    stack.append((a[-1], 0, op == "block"))
                elif op in ("if", "switch"):
                    test = s.value(a[0])
                    arms = zip(("1", "0"), a[1:]) if op == "if" else (
                        pair.split(":") for pair in a[1:])
                    for bit, arm in arms:
                        if test in ("0", "1") and bit not in (test, "?"):
                            continue
                        branch = s.fork()
                        if test not in ("0", "1", "?"):
                            branch.facts[test] = bit
                        outer = [(key, frames.copy(), values.copy(), mem.copy())
                                 for key, frames, values, mem in saved]
                        pending.append((node, stack + [(arm, 0, False)], branch, outer))
                    break
                elif op == "set":
                    dest = a[0]
                    value = s.memory.get(a[-1], "?") if a[1] == "tagat" else s.value(a[-1])
                    s.values[dest] = value
                    s.memory.pop(dest, None)
                elif op == "store":
                    s.memory.clear()
                    s.memory[a[0]] = s.value(a[1])
                elif op in ("forget", "kill"):
                    s.memory.clear()
                    if op == "kill":
                        s.values.pop(a[0], None)
                elif op in ("call", "request"):
                    dest, target, *args = a
                    actuals = [s.value(arg) for arg in args]
                    origin = actuals[0] if actuals else "?"
                    s.memory.clear()
                    if op == "call":
                        methods = self.impls[target]
                        name = self.names.get(target, "?")
                    else:
                        methods = {target}
                        name = target
                    if "?" in methods:
                        raise Incomplete("unresolved method")
                    if name != "?":
                        s.calls[name] += 1
                        name += "#" + str(s.calls[name])
                    s.values[dest] = name
                    if op == "call" and not methods and target in needed:
                        if target == node or any(key == target for key, *_ in saved):
                            raise Incomplete("recursive helper")
                        saved.append((node, stack, s.values, s.memory))
                        node, stack = target, [("0", 0, False)]
                        s.values = {f"v{i}": value for i, value in enumerate(actuals)}
                        s.memory = {}
                        continue
                    if operation not in methods:
                        continue
                    origins.add(origin)
                    if via and origin == "?":
                        raise Incomplete("unknown receiver")
                    if via and via != origin:
                        continue
                    s.count += 1
                    peak = max(peak, s.count)
                    if s.count > maximum:
                        issues.add(f"{s.count} requests via {origin} exceed {maximum}")
                    for fact, expected in (requires or {}).items():
                        actual = s.facts.get(fact)
                        if actual != str(expected):
                            issues.add(f"via {origin} needs {fact}={expected}, observed {actual or 'unknown'}")
                else:
                    raise Incomplete("loop, indirect call or unsupported control flow")
        if via and via not in origins:
            raise Incomplete("no matching receiver")
        return peak, sorted(issues)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("rules", type=Path)
    args = parser.parse_args()
    program = Program(args.file)
    status = 0
    for title, rule in json.loads(args.rules.read_text()).items():
        try:
            peak, issues = program.check(**rule)
        except Incomplete as error:
            print("INCOMPLETE", title, error)
            status = 2
            continue
        if issues:
            print("FLAG", title, *issues, sep=" | ")
            status = max(status, 1)
        else:
            print("PASS", title, "path bound", peak)
    return status


if __name__ == "__main__":
    raise SystemExit(main())
