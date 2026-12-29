# SPDX-License-Identifier: Apache-2.0
"""Validate the complete token stream after suspension lowering.

Trust the lexer, supplied import summaries and frame decisions.
Walk the source trees independently of the emitter's edits and generated arm
strings. Compare all tokens, even those outside suspension sites. This checks
the translation schema, not the semantics of Rattle futures or the driver.
"""
from bisect import bisect_left
from collections import defaultdict, deque
from itertools import count, zip_longest

from lower import CLOSE, CONTRACT, NAME, Diagnostic, lex, path, signature, word
from receivers import flatten
import moved


def tokens(text):
    return flatten(lex(text, emitted=True))


def clauses(group):
    """Split only after the arrow. A return type can contain commas."""
    items = group.kids
    i = 0
    while i < len(items):
        arrow = next(j for j in range(i, len(items)) if items[j].text == '=>')
        end = arrow + 1
        while end < len(items) and items[end].text != ',':
            end += 1
        yield items[i:arrow], items[arrow+1:end]
        i = end + 1


def answers(scope, exits, child, env, walk, annotate):
    # Partial handlers suspend their parent. Closed handlers run synchronously.
    if scope.inside.row - (scope.arms.keys() - scope.forwarded):
        result = (child, '.', 'await')
        if annotate:
            result = (('scope', scope.start.start, scope.end.end, None), *result, ())
    else:
        result = tuple(tokens(f'::resumable::run({child})'))
    if not exits and len(scope.arms) == 1:
        yield from result
        return

    value = 'rattle_scope_value'
    annotation = result_type = ()
    if exits:
        header, success = exits['return']
        name = header[1].text
        arrow = next((j for j, n in enumerate(header) if n.text == '->'), len(header))
        annotation = header[arrow+1:]
        result_type = header[3:arrow] if word(header, 2) == ':' else ()
        if not result_type:
            value = name
    if annotation:
        yield from ('let', 'rattle_scope_answer', ':')
        yield from flatten(annotation)
        yield '='
    yield 'match'
    yield from result
    yield '{'
    for _ in scope.arms:
        yield from ('::', 'core', '::', 'option', '::', 'Option', '::', 'Some', '(')
    yield value
    yield from (')' for _ in scope.arms)
    yield from ('=>', '{')
    if result_type:
        yield from ('let', name, ':')
        yield from flatten(result_type)
        yield from ('=', value, ';')
    if exits:
        yield from walk(success, scope.exits['return'].plan, env)
    else:
        yield from tokens(f'::core::option::Option::Some({value})')
    yield from ('}', ',', '_', '=>', '{')
    if exits:
        yield from walk(exits['cancel'][1], scope.exits['cancel'].plan, env)
    else:
        yield from tokens('::core::option::Option::None')
    yield from ('}', '}')
    if annotation:
        yield from (';', 'rattle_scope_answer')


def validate_plan(program):
    """Reconstruct source edges and solve residual rows by reverse reachability."""
    bodies = {}
    consumers = defaultdict(list)
    pending = deque()

    def require(ok, what):
        if not ok:
            raise Diagnostic(f'{program.crate}: suspension source mismatch: {what}')

    # Rebuild the declaration tables from the pre-lowering input. In particular,
    # checking request_counted against program.charges alone would allow a lost
    # charge to disappear from both the executable and its expected token stream.
    declarations = {}
    instances = {}
    external = {}
    for dep in program.imports:
        prefix = dep['crate'] + '::'
        charges = dep['charges'] if dep['format'] == 'rattle-suspend-counted-1' else {}
        for op, types in dep['operations'].items():
            declarations[prefix + op] = (tuple(types), charges.get(op))
        for name, row in dep['rows'].items():
            external[prefix + name] = tuple(op if '::' in op else prefix + op for op in row)
    require(external == program.external, 'imported function rows')

    def declare(owner, group):
        start = 0
        for end, node in enumerate(group.kids):
            if node.text != ';':
                continue
            method = group.kids[start:end]
            start = end + 1
            require(word(method, 0) == 'fn' and word(method, 2) == '(', 'operation header')
            key = owner + '.' + method[1].text
            require(key not in declarations, 'duplicate operation')
            args = method[2].kids
            payload = word(args, 2) if args else '()'
            tail = [part.text for part in method[3:]]
            charge = None
            if len(tail) >= 2 and tail[-2] == 'charges':
                charge = tail[-1]
                tail = tail[:-2]
            require(not tail or (len(tail) == 2 and tail[0] == '->'), 'operation signature')
            declarations[key] = ((payload, tail[1] if tail else '()'), charge)
        require(start == len(group.kids), 'unterminated operation')

    def inspect(plan, nodes):
        key = id(plan)
        require(key not in bodies, 'aliased body plans')
        bodies[key] = plan
        calls = []
        invocations = []
        scopes = iter(plan.scopes)

        def visit(items):
            i = 0
            while i < len(items):
                token = items[i]
                following = word(items, i+1)
                if token.text == 'handle' and (following == '{' or following in CONTRACT):
                    # Contracts precede the body. The body is the group immediately
                    # before "with", independent of the planner's recorded range.
                    j = next((p for p in range(i+1, len(items)-2)
                              if items[p].text == '{' and word(items, p+1) == 'with'
                              and word(items, p+2) == '{'), None)
                    scope = next(scopes, None)
                    require(j is not None and scope and (token, items[j], items[j+2]) ==
                            (scope.start, scope.body, scope.end), 'handler extent')
                    arms, forward, once, exits = [], set(), set(), {}
                    for header, expr in clauses(items[j+2]):
                        first = header[0].text
                        if first in ('cancel', 'return'):
                            exits[first] = expr
                            continue
                        relay = first == 'forward' and word(header, 1) != '.'
                        name, dot = path(header, int(relay))
                        op = name + '.' + header[dot+1].text
                        arms.append(op)
                        if relay:
                            forward.add(op)
                        if word(header, dot+3) == 'once':
                            once.add(op)
                    require(arms == list(scope.arms) and forward == scope.forwarded
                            and once == scope.mandatory and exits.keys() == scope.exits.keys(),
                            'handler clauses')
                    inspect(scope.inside, items[j].kids)
                    consumers[id(scope.inside)].append((key, set(arms) - forward))
                    for label, expr in exits.items():
                        arm = scope.exits[label]
                        require((arm.start, arm.end) == (expr[0].start, expr[-1].end), 'exit extent')
                        inspect(arm.plan, expr)
                        consumers[id(arm.plan)].append((key, set()))
                    i = j + 3
                    continue
                if token.text == 'await':
                    require(i >= 3 and moved.invocation(items, i-3), 'external await')
                    invocations.append((items[i-3], token))
                if token.text == 'perform':
                    owner, dot = path(items, i+1)
                    op = owner + '.' + word(items, dot+1)
                    require(op in program.effects and word(items, dot) == '.'
                            and word(items, dot+2) == '(', 'unknown operation')
                    calls.append((token, items[dot+2], op))
                    pending.append((key, op))
                    i = dot + 2
                    continue
                if NAME.fullmatch(token.text) and word(items, i-1) not in ('.', '::'):
                    name, end = path(items, i)
                    if word(items, end) == '(':
                        if name in program.functions:
                            consumers[id(program.functions[name].plan)].append((key, set()))
                            calls.append((token, items[end], name))
                        elif name in program.external:
                            pending.extend((key, op) for op in program.external[name])
                            calls.append((token, items[end], name))
                if token.kids:
                    visit(token.kids)
                i += 1
        visit(nodes)
        require(next(scopes, None) is None, 'extra handler')
        require(calls == plan.calls, 'operation or function target')
        require(invocations == plan.invocations, 'moved await')

    nodes = lex(program.source)
    found = set()
    i = 0
    while i < len(nodes):
        if nodes[i].text == 'suspend' and word(nodes, i+1) == 'effect':
            declare(nodes[i+2].text, nodes[i+3])
            i += 4
            continue
        if nodes[i].text == 'instance' and word(nodes, i+2) == ':':
            origin, end = path(nodes, i+3)
            instances[nodes[i+1].text] = origin
            i = end + 1
            continue
        if nodes[i].text == 'fn' and NAME.fullmatch(word(nodes, i+1)):
            name = nodes[i+1].text
            params, end = signature(nodes, i)
            fn = program.functions.get(name)
            require(fn and name not in found and (fn.keyword, fn.parameters, fn.body) ==
                    (nodes[i], nodes[params], nodes[end]), 'function extent')
            found.add(name)
            inspect(fn.plan, nodes[end].kids)
            i = end
        i += 1
    require(found == program.functions.keys(), 'function inventory')

    # Instances may precede their declaration. They inherit the original
    # operation's charge as well as its payload and reply types.
    operations = dict(declarations)
    for alias, owner in instances.items():
        for key, spec in declarations.items():
            effect, _, method = key.partition('.')
            if effect == owner:
                operations[alias + '.' + method] = spec
    require(program.effects == {op: sig for op, (sig, _) in operations.items()},
            'operation signatures')
    require(program.charges == {op: fee for op, (_, fee) in operations.items() if fee is not None},
            'operation charges')

    # Seed only source requests and imported requirements. A recursive cycle
    # cannot justify a spurious operation merely by passing it around.
    rows = defaultdict(set)
    while pending:
        key, op = pending.popleft()
        if op in rows[key]:
            continue
        rows[key].add(op)
        pending.extend((parent, op) for parent, hidden in consumers[key] if op not in hidden)
    for key, body in bodies.items():
        require(rows[key] == body.row, 'residual row')


def expected(program, *, annotate=False):
    # The optional non-token records delimit generated awaits, including
    # inner expressions and return/cancel arms. They never enter emitted code.
    channels = count(1)

    def boundary(scope, contracts, env):
        inner = dict(env)
        exits, handlers = {}, []
        yield '{'
        for header, expression in clauses(scope.end):
            if header[0].text in ('return', 'cancel'):
                exits[header[0].text] = header, expression
                continue
            relay = header[0].text == 'forward' and header[1].text != '.'
            owner, j = path(header, int(relay))
            key = owner + '.' + header[j+1].text
            payload = word(header[j+2].kids, 0) or '_'
            once = header[-1].text if word(header, j+3) == 'once' else None
            channel = f'rattle_scope_{next(channels)}'
            q, r = program.effects[key]
            inner[key] = channel + '_borrow'
            handlers.append((key, channel, relay, payload, once, expression))
            yield from tokens(f"""
                let mut {channel} = ::resumable::Channel::<{q}, {r}>::new();
                let (mut {channel}_port, {channel}_handler) = {channel}.split();
                let {channel}_borrow = &mut {channel}_port;
            """)
        child = 'rattle_scope_body'
        yield from ('let', child, '=')
        if annotate:
            yield 'begin_block', scope.start.start
        yield 'async'
        yield from flatten(contracts)
        yield '{'
        yield from walk(scope.body.kids, scope.inside, inner)
        yield '}'
        if annotate:
            yield 'end_block', scope.start.start
        yield ';'
        for key, channel, relay, payload, once, expression in handlers:
            q, r = program.effects[key]
            future = channel + '_future'
            yield from ('let', future, '=', channel + '_handler', '.',
                        'relay' if relay else 'handle', '(', child, ',')
            if relay:
                yield from (env[key], ',')
            yield from ('|', payload, ':')
            yield from tokens(q)
            yield from ('|', '->')
            yield from tokens(f'::resumable::Route<{q}, {r}>' if relay
                              else f'::core::option::Option<{r}>')
            if once:
                yield from tokens('ensures { elim result [ None ↦ ⊥ | Some _ ↦ ⊤ ] }')
            yield '{'
            if once:
                yield from ('::', 'core', '::', 'option', '::', 'Option', '::', 'Some', '(',
                            '::', 'resumable', '::', 'once', '::', 'answer', '(')
                yield from tokens(f'|{once}: ::resumable::once::Continuation<{r}>|'
                                  f' -> ::resumable::once::Answer<{r}>')
                yield '{'
            yield from flatten(expression)
            if once:
                yield from ('}', ')', ')')
            yield from ('}', ')', ';')
            child = future
        yield from answers(scope, exits, child, env, walk, annotate)
        yield '}'

    def walk(nodes, plan, env, elided=False):
        scopes = {s.start.start: s for s in plan.scopes}
        calls = {site.start: (args, key) for site, args, key in plan.calls if program.needs(key)}

        starts = sorted([*calls, *scopes, *(site.start for site, _ in plan.invocations)])

        def visit(items):
            i = 0
            while i < len(items):
                node = items[i]
                if node.start in scopes:
                    scope = scopes[node.start]
                    j = i + 1
                    while items[j].start != scope.body.start:
                        j += 1
                    yield from boundary(scope, items[i+1:j], env)
                    i = j + 3
                    continue
                boxed = node.text == 'boxed' and i+1 < len(items) and items[i+1].start in calls
                origin = items[i+1] if boxed else node
                staged = False
                if origin.start in calls:
                    args, key = calls[origin.start]
                    if key in program.effects and args.kids:
                        # The request itself precedes args. Check whether the
                        # last suspension before the closing paren lies inside.
                        last = bisect_left(starts, args.end) - 1
                        staged = starts[last] > args.start
                    if staged:
                        yield from ('{', 'let', 'rattle_scope_payload', ':', program.effects[key][0], '=', '(')
                        yield from visit(args.kids[:-1] if args.kids[-1].text == ',' else args.kids)
                        yield from (')', ';')
                if annotate and not elided and origin.start in calls:
                    args, key = calls[origin.start]
                    kind = 'request' if key in program.effects else 'call'
                    yield kind, origin.start, args.end, key
                if boxed:
                    yield from ('::', 'alloc', '::', 'boxed', '::', 'Box', '::', 'pin', '(')
                    i += 1
                    node = items[i]
                if node.start in calls:
                    args, key = calls[node.start]
                    j = i
                    while items[j].start != args.start:
                        j += 1
                    if key in program.effects:
                        yield from (env[key], '.')
                        if key in program.charges:
                            yield from ('request_counted', '(', program.charges[key], ',')
                        else:
                            yield from ('request', '(')
                        if staged:
                            yield 'rattle_scope_payload'
                        elif args.kids:
                            yield from visit(args.kids)
                        else:
                            yield from ('(', ')')
                    else:
                        yield from flatten(items[i:j])
                        yield '('
                        yield from visit(args.kids)
                        row = program.external[key] if key in program.external else sorted(program.needs(key))
                        hidden = [program.charges[k] for k in row if k in program.charges]
                        hidden.extend(env[k] for k in row)
                        for pos, name in enumerate(hidden):
                            if pos or (args.kids and args.kids[-1].text != ','):
                                yield ','
                            yield name
                    yield ')'
                    if boxed:
                        yield ')'
                    if not elided:
                        yield from ('.', 'await')
                        if annotate:
                            yield ()
                    if staged:
                        yield '}'
                    i = j + 1
                    continue
                if annotate and moved.invocation(items, i):
                    yield 'invoke', node.start, items[i+3].end, None
                yield node.text
                if annotate and node.text == 'await':
                    yield ()
                if node.text in CLOSE:
                    yield from visit(node.kids)
                    yield CLOSE[node.text]
                i += 1
        yield from visit(nodes)

    functions = {fn.keyword.start: fn for fn in program.functions.values()}
    nodes = lex(program.source)
    i = 0
    while i < len(nodes):
        node = nodes[i]
        if node.text == 'suspend' and word(nodes, i+1) == 'effect':
            i += 4
        elif node.text == 'instance' and word(nodes, i+2) == ':':
            _, end = path(nodes, i+3)
            i = end + 1
        elif node.start in functions:
            fn = functions[node.start]
            env = {key: f'rattle_scope_arg{j}' for j, key in enumerate(sorted(fn.plan.row))}
            if env and not fn.elided:
                yield 'async'
            while nodes[i].start != fn.body.start:
                item = nodes[i]
                if env and item.start == fn.parameters.start:
                    yield '('
                    yield from flatten(item.kids)
                    params = [f'{program.charges[k]}: &mut u8' for k in env if k in program.charges]
                    for key, name in env.items():
                        q, r = program.effects[key]
                        params.append(f"{name}: &mut ::resumable::Port<'_, {q}, {r}>")
                    if item.kids and item.kids[-1].text != ',':
                        yield ','
                    yield from tokens(', '.join(params))
                    yield ')'
                elif fn.elided and item.start == fn.scalar_return.start:
                    yield from tokens(f'impl ::core::future::Future<Output = {item.text}> + ::core::ops::Drop')
                else:
                    yield from flatten([item])
                i += 1
            yield '{'
            yield from walk(fn.body.kids, fn.plan, env, fn.elided)
            yield '}'
            i += 1
        else:
            yield from flatten([node])
            i += 1


def validate(program, emitted):
    for index, (want, got) in enumerate(zip_longest(expected(program), flatten(emitted)), 1):
        if want != got:
            raise Diagnostic(f'{program.crate}: suspension translation mismatch at token {index}, '
                             f'expected {want!r}, got {got!r}')
