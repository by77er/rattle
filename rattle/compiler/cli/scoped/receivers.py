# SPDX-License-Identifier: Apache-2.0
"""Check the binding at each hidden argument, before MIR erases captures."""

import re

from lower import CLOSE, Diagnostic, NAME, lex, path, word


def flatten(nodes):
    for n in nodes:
        yield n.text
        if n.text in CLOSE:
            yield from flatten(n.kids)
            yield CLOSE[n.text]


def installations(program, fn, nodes):
    """Enumerate source intervals and simultaneous bindings in lexical order."""
    for i, node in enumerate(nodes):
        if (node.text != 'handle' or word(nodes, i+1) != '{'
                or word(nodes, i+2) != 'with' or word(nodes, i+3) != '{'):
            yield from installations(program, fn, node.kids)
            continue
        group = nodes[i+3].kids
        if program.mixed and group:
            head = group[0].text
            if head in ('return', 'cancel', 'forward') or word(group, path(group, 0)[1]) == '.':
                continue
        block = nodes[i+1]
        j = 0
        while j < len(group):
            key, arrow = path(group, j)
            j = arrow + 1
            end = next((k for k in range(j, len(group)) if group[k].text == ','), len(group))
            rhs = group[j:end]
            alias, expr = None, None
            if rhs[0].text == 'forward' and NAME.fullmatch(word(rhs, 1)):
                alias = program.resolve(fn.name, path(rhs, 1)[0])
            else:
                expr = list(flatten(rhs))
                if expr[0] == 'mut':
                    expr = ['&', 'mut', '(', *expr[1:], ')']
                elif expr[0] != '&':
                    expr = ['&', '(', *expr, ')']
            yield block, program.resolve(fn.name, key), alias, expr
            j = end + 1


def expected(program, routes):
    events = []
    count = 0
    for fn in program.functions.values():
        scopes = []
        for block, key, alias, expr in installations(program, fn, fn.body.kids):
            variable = None
            if expr is not None:
                count += 1
                variable = f'{program.prefix}{count}'
                events.append((block.start, ('bind', variable, expr)))
            scopes.append((block, key, alias, variable))

        def resolve(key, offset):
            # Start at the innermost scope. Forwarding must skip siblings.
            for block, name, alias, variable in reversed(scopes):
                if name == key and block.start < offset < block.end:
                    if variable:
                        return variable
                    key, offset = alias, block.start
            if key not in fn.row:
                program.fail(fn.body, f'missing receiver for {key}')
            return f'{program.prefix}arg{sorted(fn.row).index(key)}'

        parameters = [(key, None, f'{program.prefix}arg{i}') for i, key in enumerate(sorted(fn.row))]
        for site in fn.sites:
            row = program.needs(site)
            keys = row if site.target in program.external else sorted(row)
            position = site.node.start if site.operation or site.callback_end else site.args.end - 1
            target = site.operation or program.source[site.node.start:site.callback_end or site.args.start]
            method = list(flatten(lex(target)))[-1]
            active = {}
            for block, name, alias, variable in scopes:
                if block.start < site.node.start < block.end:
                    active.setdefault(block.start, []).append((name, alias, variable))
            stack = [active[i] for i in sorted(active, reverse=True)] + [parameters]
            for key in keys:
                routes.append((position, dict(crate=program.crate, function=fn.name,
                                              offset=site.node.start, method=method,
                                              key=key, frames=stack)))
                events.append((position, ('use', resolve(key, site.node.start), method)))
    return [event for _, event in sorted(events, key=lambda pair: pair[0])]


def observed(nodes, variable, owner=None):
    for i, node in enumerate(nodes):
        if variable.fullmatch(node.text):
            if word(nodes, i-1) == 'let':
                end = next((j for j in range(i+2, len(nodes)) if nodes[j].text == ';'), len(nodes))
                if word(nodes, i+1) != '=' or end == len(nodes):
                    raise Diagnostic('invalid generated installation')
                yield 'bind', node.text, list(flatten(nodes[i+2:end]))
            elif word(nodes, i+1) != ':':
                yield 'use', node.text, owner
        if node.kids and not (node.text == '{' and word(nodes, i-1) == 'effects'):
            yield from observed(node.kids, variable, word(nodes, i-1))


def validate(program, code):
    variable = re.compile(re.escape(program.prefix) + r'(?:arg)?[0-9]+')
    routes = []
    want = expected(program, routes)
    got = list(observed(lex(code, emitted=True), variable))
    if want != got:
        index = next(i for i, (a, b) in enumerate(zip(want+[None], got+[None])) if a != b)
        raise Diagnostic(f'{program.crate}: receiver mismatch at occurrence {index+1}: '
                         f'expected {(want+[None])[index]}, got {(got+[None])[index]}')
    uses = (name for kind, name, _ in got if kind == 'use')
    ordered = (route for _, route in sorted(routes, key=lambda pair: pair[0]))
    return [dict(route, receiver=name) for route, name in zip(ordered, uses, strict=True)]
