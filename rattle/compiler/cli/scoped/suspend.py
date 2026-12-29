#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Elaborate named, single-shot requests into typed, pinned coroutine slots.

This front end accepts a flat set of free functions. It emits regular Rattle
source. The output and any dependencies must be checked together by Rattle.
"""
from __future__ import annotations

import argparse
from bisect import bisect_right
from copy import deepcopy
from dataclasses import dataclass, field
import hashlib
import json
import moved
from pathlib import Path
import sys

from lower import CONTRACT, Diagnostic, NAME, Node, PRIMITIVES, checked_imports, lex, path, signature, word


@dataclass
class Body:
    # Each edge either requests an operation or calls a function's entire row.
    invocations: list[tuple[Node, Node]] = field(default_factory=list)
    calls: list[tuple[Node, Node, str]] = field(default_factory=list)
    scopes: list[Scope] = field(default_factory=list)
    row: set[str] = field(default_factory=set)


@dataclass
class Exit:
    name: str
    start: int
    end: int
    result_type: str
    answer_type: str
    plan: Body = field(default_factory=Body)


@dataclass
class Scope:
    start: Node
    body: Node
    end: Node
    arms: dict[str, tuple[str, str]]
    exits: dict[str, Exit]
    forwarded: set[str]
    mandatory: set[str]
    clauses: str
    inside: Body = field(default_factory=Body)

    def residual(self):
        return self.inside.row - (self.arms.keys() - self.forwarded)


@dataclass
class Function:
    keyword: Node
    parameters: Node
    body: Node
    scalar_return: Node | None = None
    plan: Body = field(default_factory=Body)
    elided: bool = False


class Program:
    def __init__(self, source, crate="app", deps=()):
        self.source, self.crate = source, crate
        self.effects = {}
        self.charges = {}
        self.external = {}
        self.functions = {}
        self.edits = []
        self.instances = {}
        self.boxed = {}
        self.index = 0
        # Preserve the supplied ABI independently of the mutable lowering tables.
        deps = tuple(deps)
        self.imports = deepcopy(deps)
        for dep in deps:
            if not isinstance(dep, dict) or dep.get("format") not in ("rattle-suspend-1", "rattle-suspend-counted-1"):
                raise Diagnostic("incompatible suspension summary")
            prefix = dep["crate"] + "::"
            if not NAME.fullmatch(dep["crate"]):
                raise Diagnostic("expected a dependency crate name")
            for op, types in dep["operations"].items():
                if not isinstance(types, (tuple, list)) or len(types) != 2 or not all(
                    isinstance(t, str) and (NAME.fullmatch(t) or t == "()") for t in types
                ):
                    raise Diagnostic("invalid suspended signature")
                if prefix + op in self.effects:
                    raise Diagnostic(f"duplicate operation {prefix + op}")
                self.effects[prefix + op] = tuple(types)
            if dep["format"] == "rattle-suspend-counted-1":
                if not isinstance(dep.get("charges"), dict) or not dep["charges"]:
                    raise Diagnostic("missing suspended counters")
                for op, counter in dep["charges"].items():
                    if op not in dep["operations"] or not self.counter_name(counter):
                        raise Diagnostic("invalid suspended counter")
                    self.charges[prefix + op] = counter
            for fn, row in dep["rows"].items():
                if prefix + fn in self.external:
                    raise Diagnostic(f"duplicate function {prefix + fn}")
                # The producer's sorted order is the ABI. Prefixing local names
                # may change their relative order against imported operations.
                self.external[prefix + fn] = tuple(name if "::" in name else prefix + name for name in row)

        self.headers(lex(source))
        # A different slot per operation and per instance, even when their
        # argument and return representations happen to be the same.
        declared = dict(self.effects)
        for name, (origin, node) in self.instances.items():
            if any(k.startswith(name + ".") for k in declared):
                self.fail(node, f"instance {name} conflicts with an effect")
            members = {name + "." + k.split(".")[1]: v for k, v in declared.items()
                       if k.startswith(origin + ".")}
            if not members:
                self.fail(node, f"unknown effect {origin} in instance {name}")
            self.effects.update(members)
            for key in members:
                original = origin + "." + key.split(".")[1]
                if original in self.charges:
                    self.charges[key] = self.charges[original]
        for fn in self.functions.values():
            self.scan(fn.plan, fn.body.kids)
        changed = True
        while changed:
            changed = False
            for fn in self.functions.values():
                changed |= self.solve(fn.plan)
        for fn in self.functions.values():
            for op in fn.plan.row:
                if op not in self.effects:
                    self.fail(fn.keyword, f"missing operation declaration for {op}")
            self.check_counters(fn.body, fn.plan.row)
        self.storage()
        if "main" in self.functions and self.functions["main"].plan.row:
            self.fail(self.functions["main"].keyword,
                      "unhandled suspension " + ", ".join(sorted(self.functions["main"].plan.row)))

    @staticmethod
    def counter_name(name):
        return (isinstance(name, str) and NAME.fullmatch(name) and name != "_"
                and not name.startswith(("RattleScope", "rattle_scope_")))

    def counters(self, row):
        return [self.charges[key] for key in row if key in self.charges]

    def check_counters(self, body, row):
        # The caller supplies these exclusive borrows. Only generated code may
        # update or rebind them. Contracts outside the body can mention them.
        counters = self.counters(row)
        if len(set(counters)) != len(counters):
            self.fail(body, "use distinct counters for simultaneous operations")
        if counters:
            def check(nodes):
                # Only ghost clauses on the moved future may mention a
                # reserved counter. Its executable body remains checked.
                i = 0
                while i < len(nodes):
                    end = moved.block(nodes, i)
                    if end is not None:
                        i = end
                    node = nodes[i]
                    i += 1
                    if node.text in counters:
                        self.fail(node, f"reserved request counter {node.text} in computation")
                    check(node.kids)
            check(body.kids)

    def request_method(self, key):
        return "request_counted" if key in self.charges else "request"

    def storage(self):
        """Require finite inline futures. A boxed edge breaks a layout cycle."""
        def inline(plan):
            for site, _, target in plan.calls:
                if site.start not in self.boxed and target in self.functions and self.needs(target):
                    yield site, target
            for scope in plan.scopes:
                # A fully handled child is driven synchronously and the
                # parent doesn't hold that child over an await.
                if scope.residual():
                    yield from inline(scope.inside)
                for arm in scope.exits.values():
                    yield from inline(arm.plan)

        visiting, done = set(), set()

        def visit(name):
            if name in done:
                return
            visiting.add(name)
            for site, target in inline(self.functions[name].plan):
                if target in visiting:
                    self.fail(site, f"recursive suspension through {target} needs indirection; "
                              f"use boxed {target}(...) or an explicit work stack")
                visit(target)
            visiting.remove(name)
            done.add(name)

        for name, fn in self.functions.items():
            if fn.plan.row:
                visit(name)
                fn.elided = not self.counters(fn.plan.row) and self.forwarder(fn)

    def forwarder(self, fn):
        # Keep public ABI, contracts, generics, nontrivial arguments and
        # owned resources in their original frames. Never move a computation
        # with observable effects from the first poll into construction.
        if fn.scalar_return is None or len(fn.plan.calls) != 1 or fn.plan.scopes:
            return False
        site, args, target = fn.plan.calls[0]
        if site is not fn.body.kids[0] or args is not fn.body.kids[-1]:
            return False
        if target not in self.functions and target not in self.effects:
            return False
        params, names = fn.parameters.kids, set()
        for i in range(0, len(params), 4):
            if (not NAME.fullmatch(word(params, i)) or word(params, i+1) != ":"
                    or word(params, i+2) not in PRIMITIVES or word(params, i+3) not in ("", ",")):
                return False
            names.add(params[i].text)
        return all(arg.text in names or arg.text in (",", "true", "false")
                   or arg.text.isdigit() for arg in args.kids)

    def fail(self, node, message):
        line = self.source.count("\n", 0, node.start) + 1
        raise Diagnostic(f"{self.crate}:{line}: {message}")

    def declaration(self, name, group):
        if not group.kids or any(k.startswith(name + ".") for k in self.effects):
            self.fail(group, f"empty or duplicate effect {name}")
        methods = group.kids
        i = 0
        while i < len(methods):
            if (word(methods, i) != "fn" or word(methods, i + 2) != "("
                    or not NAME.fullmatch(word(methods, i + 1))):
                self.fail(methods[i], "expected an operation declaration")
            key = name + "." + word(methods, i + 1)
            if key in self.effects:
                self.fail(methods[i], f"duplicate operation {key}")
            args = methods[i + 2].kids
            if args and (len(args) != 3 or word(args, 1) != ":" or not NAME.fullmatch(args[0].text)):
                self.fail(methods[i], "use one named payload or no arguments")
            payload = word(args, 2) if args else "()"
            i += 3
            reply = "()"
            if word(methods, i) == "->":
                reply = word(methods, i + 1)
                i += 2
            if word(methods, i) == "charges":
                counter = word(methods, i+1)
                if not self.counter_name(counter):
                    self.fail(methods[i], "expected a counter name")
                self.charges[key] = counter
                i += 2
            if word(methods, i) != ";" or not all(
                value == "()" or NAME.fullmatch(value) for value in (payload, reply)
            ):
                self.fail(group, "expected simple payload and reply types without extra clauses")
            self.effects[key] = (payload, reply)
            i += 1

    def headers(self, nodes):
        i = 0
        while i < len(nodes):
            n = nodes[i]
            if n.text == "suspend" and word(nodes, i+1) == "effect":
                name = word(nodes, i+2)
                if not NAME.fullmatch(name) or word(nodes, i+3) != "{":
                    self.fail(n, "expected suspend effect Name { ... }")
                if word(nodes, i-1) == "pub":
                    self.fail(n, "suspend effects are exported by the operation summary")
                self.declaration(name, nodes[i+3])
                self.edits.append((n.start, nodes[i+3].end, ""))
                i += 4
            elif n.text == "instance" and word(nodes, i+2) == ":":
                name = word(nodes, i+1)
                typ, end = path(nodes, i+3)
                if word(nodes, end) != ";" or not NAME.fullmatch(name) or name in self.instances:
                    self.fail(n, "invalid or duplicate instance")
                self.instances[name] = (typ, n)
                self.edits.append((n.start, nodes[end].end, ""))
                i = end + 1
            elif n.text == "fn" and NAME.fullmatch(word(nodes, i+1)):
                name = nodes[i+1].text
                if name in self.functions:
                    self.fail(n, f"duplicate function {name}")
                if word(nodes, i-1) == "async":
                    self.fail(n, "this pass inserts async on functions with outstanding requests")
                p, b = signature(nodes, i)
                if nodes[b].text != "{":
                    self.fail(n, "missing function body")
                private = word(nodes, i-1) in ("", "{", ";")
                simple = (private and p == i+2 and b == p+3 and word(nodes, p+1) == "->"
                          and word(nodes, p+2) in PRIMITIVES)
                self.functions[name] = Function(n, nodes[p], nodes[b], nodes[p+2] if simple else None)
                i = b + 1
            else:
                i += 1

    def annotation(self, nodes, marker):
        # Leave type resolution to Rattle. Track angle brackets so the comma
        # inside Result<T, E> cannot be mistaken for another handler clause.
        start = end = marker + 1
        depth = 0
        while end < len(nodes):
            token = nodes[end].text
            if token in ("=>", "->") or (token == "," and not depth):
                break
            if token == "<":
                depth += 1
            elif token == ">":
                depth -= 1
            elif not (NAME.fullmatch(token) or token.startswith("'")
                      or token in ("(", "[", "&", "::", ",")):
                self.fail(nodes[end], "unsupported return clause type")
            if depth < 0:
                break
            end += 1
        if start == end or depth:
            self.fail(nodes[marker], "missing or unbalanced return clause type")
        return self.source[nodes[start].start:nodes[end-1].end], end

    def check_operation_clause(self, nodes):
        # Unlike return/cancel exits, each operation arm becomes a synchronous
        # callback. Its source is copied verbatim after direct elaboration.
        for i, node in enumerate(nodes):
            if (node.text == "perform" and word(nodes, i-1) not in (".", "::")
                    and NAME.fullmatch(word(nodes, i+1))):
                name, j = path(nodes, i+1)
                key = name + "." + word(nodes, j+1)
                if word(nodes, j) == "." and word(nodes, j+2) == "(" and key in self.effects:
                    self.fail(node, f"cannot suspend for {key} inside an operation clause")
            # A macro can consume an arbitrary token tree (stringify!
            # for example). Leave its expansion to the native checker.
            macro = (word(nodes, i-1) == "!" and NAME.fullmatch(word(nodes, i-2))
                     and word(nodes, i-2) not in ("if", "while", "return", "match"))
            if node.kids and not macro:
                self.check_operation_clause(node.kids)

    def arms(self, group):
        # Operation closures may inspect local state, but cannot suspend.
        nodes, arms, exits, i = group.kids, {}, {}, 0
        forwarded, mandatory = set(), set()
        while i < len(nodes):
            if nodes[i].text in ("return", "cancel"):
                clause = nodes[i].text
                if clause in exits:
                    self.fail(nodes[i], "duplicate " + clause)
                var = word(nodes, i + 1) if clause == "return" else "_"
                arrow = i + (2 if clause == "return" else 1)
                result_type = answer_type = ""
                if clause == "return":
                    if word(nodes, arrow) == ":":
                        result_type, arrow = self.annotation(nodes, arrow)
                    if word(nodes, arrow) == "->":
                        answer_type, arrow = self.annotation(nodes, arrow)
                if not NAME.fullmatch(var) or word(nodes, arrow) != "=>":
                    self.fail(nodes[i], "expected return value => ... or cancel => ...")
                start = end = arrow + 1
                while end < len(nodes) and nodes[end].text != ",":
                    end += 1
                if start == end:
                    self.fail(nodes[i], "missing " + clause + " body")
                arm = Exit(var, nodes[start].start, nodes[end-1].end, result_type, answer_type)
                self.scan(arm.plan, nodes[start:end], True)
                exits[clause] = arm
                i = end + 1
                continue
            forwarding = nodes[i].text == "forward" and word(nodes, i+1) != "."
            name, j = path(nodes, i + int(forwarding))
            key = name + "." + word(nodes, j+1)
            if word(nodes, j) != "." or key not in self.effects:
                self.fail(nodes[i], f"unknown operation {key}")
            if forwarding:
                if key in self.charges:
                    self.fail(nodes[i], "cannot forward a counted operation")
                forwarded.add(key)
            if key in arms:
                self.fail(nodes[i], f"duplicate handler for {key}")
            arrow = j + 3
            continuation = None
            if word(nodes, arrow) == "once":
                continuation = word(nodes, arrow + 1)
                if forwarding or not NAME.fullmatch(continuation) or continuation == "_":
                    self.fail(nodes[arrow], "expected a named local continuation without forwarding")
                arrow += 2
            if word(nodes, j+2) != "(" or word(nodes, arrow) != "=>":
                self.fail(nodes[i], "expected Effect.operation(argument) => reply")
            args = nodes[j+2].kids
            arity = 0 if self.effects[key][0] == "()" else 1
            if len(args) != arity or (args and not NAME.fullmatch(args[0].text)):
                self.fail(nodes[j+2], f"expected {arity} parameter(s) for {key}")
            start = end = arrow + 1
            while end < len(nodes) and nodes[end].text != ",":
                end += 1
            if start == end:
                self.fail(nodes[i], "missing handler body")
            self.check_operation_clause(nodes[start:end])
            expr = self.source[nodes[start].start:nodes[end-1].end]
            if continuation:
                mandatory.add(key)
                if args and continuation == args[0].text:
                    self.fail(nodes[i], "continuation shadows its payload")
                reply = self.effects[key][1]
                # Generated paths must start at a dependency. In particular
                # a source function named Some could turn a reply into None.
                # The private receipt ensures the callback consumes its one
                # reply right. Execution resumes on the driver's next poll.
                expr = (f"::core::option::Option::Some(::resumable::once::answer(|{continuation}: "
                        f"::resumable::once::Continuation<{reply}>| -> ::resumable::once::Answer<{reply}> "
                        f"{{ {expr} }}))")
            arms[key] = (args[0].text if args else "_", expr)
            i = end + 1
        if not arms:
            self.fail(group, "missing handler clause")
        if exits and len(exits) != 2:
            self.fail(group, "provide both return and cancel for an answer transformation")
        return arms, exits, forwarded, mandatory

    def scan(self, body, nodes, in_scope=False):
        i = 0
        while i < len(nodes):
            n = nodes[i]
            if n.text == "handle" and (word(nodes, i+1) == "{" or word(nodes, i+1) in CONTRACT):
                # Clauses belong to the generated async block. Keep their
                # original text and let Rattle check names, types and proofs.
                j = i + 1
                while word(nodes, j) in CONTRACT:
                    clause = nodes[j]
                    j += 1
                    if NAME.fullmatch(word(nodes, j)) and word(nodes, j) not in CONTRACT:
                        j += 1  # optional clause name
                    if word(nodes, j) != "{":
                        self.fail(clause, "expected a braced handler body clause")
                    j += 1
                if word(nodes, j) != "{":
                    self.fail(n, "missing handled block after clauses")
                if word(nodes, j+1) != "with" or word(nodes, j+2) != "{":
                    self.fail(n, "missing with block")
                clauses = self.source[n.end:nodes[j].start] if j > i + 1 else " "
                scope = Scope(n, nodes[j], nodes[j+2], *self.arms(nodes[j+2]), clauses)
                body.scopes.append(scope)
                self.scan(scope.inside, scope.body.kids, True)
                i = j + 3
                continue
            if n.text == "boxed" and NAME.fullmatch(word(nodes, i+1)):
                target, j = path(nodes, i+1)
                if target not in self.functions or word(nodes, j) != "(":
                    self.fail(n, "boxed expects a local suspending call")
                self.boxed[nodes[i+1].start] = n
            if n.text == "await":
                if not in_scope or i < 3 or not moved.invocation(nodes, i-3):
                    self.fail(n, "external waits need an explicit asynchronous driver")
                body.invocations.append((nodes[i-3], n))
            if in_scope and n.text in ("return", "break", "continue", "?"):
                self.fail(n, "control flow across a suspension boundary is unsupported")
            if n.text == "perform":
                name, j = path(nodes, i+1)
                key = name + "." + word(nodes, j+1)
                if word(nodes, j) != "." or word(nodes, j+2) != "(" or key not in self.effects:
                    self.fail(n, f"unknown request {key}")
                args = nodes[j+2]
                if bool(args.kids) != (self.effects[key][0] != "()"):
                    self.fail(n, f"incorrect payload for {key}")
                body.calls.append((n, args, key))
                i = j + 2
                continue
            if NAME.fullmatch(n.text) and word(nodes, i-1) not in (".", "::"):
                name, j = path(nodes, i)
                if name in self.functions or name in self.external:
                    if word(nodes, j) == "(":
                        body.calls.append((n, nodes[j], name))
                    elif word(nodes, j) == "::":
                        self.fail(n, "unsupported explicit generic invocation")
            if n.kids:
                self.scan(body, n.kids, in_scope)
            i += 1

    def needs(self, name):
        if name in self.effects:
            return {name}
        if name in self.functions:
            return self.functions[name].plan.row
        return self.external[name]

    def solve(self, body):
        before = len(body.row)
        for _, _, target in body.calls:
            body.row.update(self.needs(target))
        changed = False
        for scope in body.scopes:
            changed |= self.solve(scope.inside)
            body.row.update(scope.residual())
            # Both exits run after this boundary has been removed. A request
            # for the same operation here needs its enclosing handler.
            for arm in scope.exits.values():
                changed |= self.solve(arm.plan)
                body.row.update(arm.plan.row)
        return changed or len(body.row) != before

    def render(self, edits, start, end):
        parts, last = [], start
        for a, b, text in sorted(edits):
            if a < last or b > end:
                raise Diagnostic("overlapping suspension sites")
            parts.extend([self.source[last:a], text])
            last = b
        return "".join(parts) + self.source[last:end]

    def exit_expr(self, arm, bindings):
        edits = []
        self.elaborate(arm.plan, bindings, edits)
        return self.render(edits, arm.start, arm.end)

    def answer(self, scope, bindings, result):
        # All installed operations share one answer. In the absence of
        # explicit clauses, flatten their nested Options at this boundary.
        if not scope.exits and len(scope.arms) == 1:
            return result
        value = "rattle_scope_value"
        returned = "::core::option::Option::Some(rattle_scope_value)"
        canceled = "::core::option::Option::None"
        answer_type = ""
        if scope.exits:
            success = scope.exits["return"]
            answer_type = success.answer_type
            returned = self.exit_expr(success, bindings)
            canceled = self.exit_expr(scope.exits["cancel"], bindings)
            if success.result_type:
                returned = f"let {success.name}: {success.result_type} = {value}; {returned}"
            else:
                value = success.name
        some = "::core::option::Option::Some(" * len(scope.arms) + value + ")" * len(scope.arms)
        match = f"match {result} {{ {some} => {{ {returned} }}, _ => {{ {canceled} }} }}"
        if answer_type:
            return f"let rattle_scope_answer: {answer_type} = {match}; rattle_scope_answer"
        return match

    def elaborate(self, plan, bindings, edits, *, elided=False):
        # Hidden mutable arguments must not be borrowed across another
        # suspension in the payload. Locate nested sites by source offset.
        sites = sorted([n.start for n, _, key in plan.calls if self.needs(key)]
                       + [scope.start.start for scope in plan.scopes]
                       + [n.start for n, _ in plan.invocations])
        for n, args, target in plan.calls:
            boxed = self.boxed.get(n.start)
            if boxed and not self.needs(target):
                self.fail(boxed, "boxed requires a suspension")
            if target in self.effects:
                counter = self.charges[target] + ", " if target in self.charges else ""
                call = f"{bindings[target]}.{self.request_method(target)}({counter}"
                pos = bisect_right(sites, args.start)
                if args.kids and pos < len(sites) and sites[pos] < args.end:
                    # Keep the await inside the block so the payload's
                    # temporaries never extend beyond this expression.
                    payload = "rattle_scope_payload"
                    end = args.kids[-1].start if args.kids[-1].text == "," else args.end - 1
                    edits.append((n.start, args.start + 1,
                                  f"{{ let {payload}: {self.effects[target][0]} = ("))
                    edits.append((end, args.end, f"); {call}{payload}).await }}"))
                    continue
                edits.append((n.start, args.start + 1, call))
                extra = "" if args.kids else "()"
            elif self.needs(target):
                comma = ", " if args.kids and args.kids[-1].text != "," else ""
                order = self.external[target] if target in self.external else sorted(self.needs(target))
                extra = comma + ", ".join(self.counters(order) + [bindings[k] for k in order])
            else:
                continue
            if boxed:
                edits.append((boxed.start, n.start, "::alloc::boxed::Box::pin("))
            suffix = "))" if boxed else ")"
            edits.append((args.end - 1, args.end, extra + suffix + ("" if elided else ".await")))

        for scope in plan.scopes:
            self.check_counters(scope.body, scope.inside.row)
            env = dict(bindings)
            pre, post = [], []
            for key, (name, expr) in scope.arms.items():
                if key not in scope.inside.row:
                    self.fail(scope.start, f"no request for {key} in handled block")
                self.index += 1
                var = f"rattle_scope_{self.index}"
                q, r = self.effects[key]
                pre.extend([f"let mut {var} = ::resumable::Channel::<{q}, {r}>::new(); ",
                            f"let (mut {var}_port, {var}_handler) = {var}.split(); ",
                            f"let {var}_borrow = &mut {var}_port; "])
                env[key] = var + "_borrow"
                if key in scope.forwarded:
                    action = f"|{name}: {q}| -> ::resumable::Route<{q}, {r}> {{ {expr} }}"
                    post.append((var, "relay", f"{bindings[key]}, {action}"))
                else:
                    guarantee = (" ensures { elim result [ None ↦ ⊥ | Some _ ↦ ⊤ ] }"
                                 if key in scope.mandatory else "")
                    post.append((var, "handle", f"|{name}: {q}| -> ::core::option::Option<{r}>{guarantee} {{ {expr} }}"))
            self.elaborate(scope.inside, env, edits)
            child = "rattle_scope_body"
            end = ["}; "]
            for var, method, action in post:
                end.append(f"let {var}_future = {var}_handler.{method}({child}, {action}); ")
                child = var + "_future"
            result = f"{child}.await" if scope.residual() else f"::resumable::run({child})"
            end.append(self.answer(scope, bindings, result) + " }")
            edits.extend([
                (scope.start.start, scope.body.start + 1,
                 "{ " + "".join(pre) + "let rattle_scope_body = async" + scope.clauses + "{"),
                (scope.body.end - 1, scope.end.end, "".join(end)),
            ])

    def emit(self):
        edits = list(self.edits)
        self.index = 0
        for fn in self.functions.values():
            env = {op: f"rattle_scope_arg{i}" for i, op in enumerate(sorted(fn.plan.row))}
            if env:
                if fn.elided:
                    typ = fn.scalar_return
                    edits.append((typ.start, typ.end,
                                  f"impl ::core::future::Future<Output = {typ.text}> + ::core::ops::Drop"))
                else:
                    edits.append((fn.keyword.start, fn.keyword.start, "async "))
                args = [f"{v}: &mut ::resumable::Port<'_, {self.effects[k][0]}, {self.effects[k][1]}>"
                        for k, v in env.items()]
                args = [f"{name}: &mut u8" for name in self.counters(env)] + args
                sep = ", " if fn.parameters.kids and fn.parameters.kids[-1].text != "," else ""
                end = fn.parameters.end-1
                edits.append((end, end, sep + ", ".join(args)))
            self.elaborate(fn.plan, env, edits, elided=fn.elided)
        # Mixed lowering relocates direct handler identifiers through these edits.
        self.output_edits = sorted(edits)
        return self.render(edits, 0, len(self.source))

    def summary(self):
        charges = {k: v for k, v in self.charges.items() if "::" not in k}
        metadata = ({"format": "rattle-suspend-counted-1", "charges": charges}
                    if charges else {"format": "rattle-suspend-1"})
        return {**metadata, "crate": self.crate,
                "source_sha256": hashlib.sha256(self.source.encode()).hexdigest(),
                "operations": {k: v for k, v in self.effects.items() if "::" not in k},
                "rows": {k: sorted(fn.plan.row) for k, fn in self.functions.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("-o", "--output", type=Path, required=True)
    parser.add_argument("--crate", default="app")
    parser.add_argument("--backend", choices=("async", "local"), default="async",
                        help="select stack transfers for synchronous one-shot handlers with local")
    parser.add_argument("--summary", type=Path)
    parser.add_argument("--dep", action="append", nargs=3, default=[],
                        metavar=("CRATE", "SOURCE", "SUMMARY"))
    args = parser.parse_args()
    try:
        frontend = Program
        if args.backend == "local":
            from combined import LocalProgram as frontend
        program = frontend(args.input.read_text(), args.crate,
                           checked_imports(args.dep, frontend))
        code = program.emit()
        if args.summary:
            args.summary.write_text(json.dumps(program.summary(), indent=2, sort_keys=True) + "\n")
        args.output.write_text(code)
    except (Diagnostic, OSError, KeyError, json.JSONDecodeError, TypeError, AttributeError) as e:
        sys.exit(f"error: {e}")


if __name__ == "__main__":
    main()
