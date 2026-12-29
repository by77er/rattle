# SPDX-License-Identifier: Apache-2.0
"""Check the binding at each hidden argument, before MIR erases captures."""

from collections import defaultdict, deque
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


def validate_rows(program, scopes):
    """Recompute minimal receiver needs without using inferred rows or site.env."""
    calls = defaultdict(list)
    queue = deque()
    rows = {name: {} for name in program.functions}

    def require(owner, offset, key, exclusive):
        for block, name, alias, expr in reversed(scopes[owner]):
            if key != name or not block.start < offset < block.end:
                continue
            if expr is not None:
                if exclusive and expr[:2] != ['&', 'mut']:
                    program.fail(block, f'{name} needs an exclusive handler')
                return
            # Forwarding consults the environment outside the entire group.
            key, offset = alias, block.start
        row = rows[owner]
        if key not in row or (exclusive and not row[key]):
            row[key] = exclusive
            queue.append((owner, key, exclusive))

    for fn in program.functions.values():
        for site in fn.sites:
            at = site.node.start
            if site.operation:
                effect = program.instances.get(site.target, site.target)
                require(fn.name, at, site.target, program.effects[effect][site.operation])
            elif site.target in rows:
                calls[site.target].append((fn.name, at))
            else:
                for key, exclusive in program.external[site.target].items():
                    require(fn.name, at, key, exclusive)

    while queue:
        target, key, exclusive = queue.popleft()
        for owner, at in calls[target]:
            require(owner, at, key, exclusive)
    for name, row in rows.items():
        fn = program.functions[name]
        if row != fn.row:
            program.fail(fn.body, f'direct receiver requirements disagree for {name}')


def expected(program, routes, bindings):
    events = []
    count = 0
    installed = {fn.name: list(installations(program, fn, fn.body.kids))
                 for fn in program.functions.values()}
    validate_rows(program, installed)
    for fn in program.functions.values():
        scopes = []
        for block, key, alias, expr in installed[fn.name]:
            variable = None
            intro = bindings.setdefault(block.start, [])
            if expr is not None:
                count += 1
                variable = f'{program.prefix}{count}'
                intro.extend(['let', variable, '=', *expr, ';'])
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
        # A request can contain another request in an argument. Order by
        # closing parenthesis, independently of the hidden argument position.
        sites = sorted(fn.sites, key=lambda site: site.args.end)
        for order, site in enumerate(sites):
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
            target_path = site.target
            if site.operation:
                target_path = program.instances.get(site.target, site.target)
            for index, key in enumerate(keys):
                slot = 0 if site.operation else index - len(keys)
                routes.append((position, dict(crate=program.crate, function=fn.name,
                                              offset=site.node.start, method=method, call_order=order,
                                              key=key, slot=slot, frames=stack,
                                              target=target_path, callback=site.callback_end is not None,
                                              mixed=program.mixed)))
                events.append((position, ('use', resolve(key, site.node.start), method)))
    return [event for _, event in sorted(events, key=lambda pair: pair[0])]


def observed(nodes, variable, owner=None):
    for i, node in enumerate(nodes):
        if variable.fullmatch(node.text):
            if word(nodes, i-1) == 'let':
                end = next((j for j in range(i+2, len(nodes)) if nodes[j].text == ';'), len(nodes))
                if word(nodes, i+1) != '=' or end == len(nodes):
                    raise Diagnostic('invalid generated installation')
                yield 'bind', node.text, list(flatten(nodes[i+2:end])), node.start
            elif word(nodes, i+1) != ':':
                # User arguments may contain commas. Count the generated
                # suffix by token distance from the closing parenthesis.
                last = len(nodes) - int(nodes[-1].text == ',')
                if ((i and nodes[i-1].text != ',') or
                        (i + 1 < len(nodes) and nodes[i+1].text != ',')):
                    raise Diagnostic('receiver mismatch: expected a bare argument')
                yield 'use', node.text, owner, i, last, node.start
        if node.kids and not (node.text == '{' and word(nodes, i-1) == 'effects'):
            yield from observed(node.kids, variable, word(nodes, i-1))


def validate(program, code, *, infer_allowances=False):
    variable = re.compile(re.escape(program.prefix) + r'(?:arg)?[0-9]+')
    routes = []
    bindings = {}
    import bodycheck
    for fn in program.functions.values():
        bodycheck.validate_targets(program, fn)
    want = expected(program, routes, bindings)
    emitted = lex(code, emitted=True)
    got = list(observed(emitted, variable))
    ordered = [route for _, route in sorted(routes, key=lambda pair: pair[0])]
    uses = [e for e in got if e[0] == 'use']
    # The compiler reports UTF-8 offsets, while the lexer indexes characters.
    offsets = {e[1]: len(code[:e[3]].encode('utf-8')) for e in got if e[0] == 'bind'}
    got = [e[:3] for e in got]
    if want != got:
        index = next(i for i, (a, b) in enumerate(zip(want+[None], got+[None])) if a != b)
        raise Diagnostic(f'{program.crate}: receiver mismatch at occurrence {index+1}: '
                         f'expected {(want+[None])[index]}, got {(got+[None])[index]}')
    for route, (_, name, _, index, end, _) in zip(ordered, uses, strict=True):
        slot = route['slot']
        expected_index = 0 if slot == 0 else end + 2 * slot + 1
        if index != expected_index:
            raise Diagnostic(f'{program.crate}: receiver mismatch: {name} expected at argument {slot}')
        route['receiver'] = name
        if name in offsets:
            route['binding_byte'] = offsets[name]
    bodycheck.validate(program, emitted, ordered, bindings, infer_allowances=infer_allowances)
    return ordered
