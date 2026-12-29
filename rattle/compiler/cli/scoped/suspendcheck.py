# SPDX-License-Identifier: Apache-2.0
"""Validate the complete token stream after suspension lowering.

Trust the lexer, resolved operation types, rows, call sites and frame decisions.
Walk the source trees independently of the emitter's edits and generated arm
strings. Compare all tokens, even those outside suspension sites. This checks
the translation schema, not the semantics of Rattle futures or the driver.
"""
from itertools import count, zip_longest

from lower import CLOSE, Diagnostic, lex, path, word
from receivers import flatten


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


def answers(scope, exits, child, env, walk):
    # Partial handlers suspend their parent. Closed handlers run synchronously.
    if scope.inside.row - (scope.arms.keys() - scope.forwarded):
        result = (child, '.', 'await')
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


def expected(program):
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
        yield from ('let', child, '=', 'async')
        yield from flatten(contracts)
        yield '{'
        yield from walk(scope.body.kids, scope.inside, inner)
        yield from ('}', ';')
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
        yield from answers(scope, exits, child, env, walk)
        yield '}'

    def walk(nodes, plan, env, elided=False):
        scopes = {s.start.start: s for s in plan.scopes}
        calls = {site.start: (args, key) for site, args, key in plan.calls if program.needs(key)}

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
                        if args.kids:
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
                    i = j + 1
                    continue
                yield node.text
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
