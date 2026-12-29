# SPDX-License-Identifier: Apache-2.0
"""Check that direct elaboration preserves every surrounding body token."""
from collections import defaultdict
from itertools import zip_longest

from lower import CLOSE, Diagnostic, NAME, lex, path, signature, word
from receivers import flatten


def bodies(nodes, namespace=''):
    i = 0
    while i < len(nodes):
        token, name = nodes[i].text, word(nodes, i+1)
        if token == 'mod' and word(nodes, i+2) == '{':
            yield from bodies(nodes[i+2].kids, (namespace or 'crate::') + name + '::')
            i += 2
        elif token == 'fn' and NAME.fullmatch(name):
            _, i = signature(nodes, i)
            yield namespace + name, nodes[i]
        i += 1


def callback(program, site, receivers):
    # Check the entire adapter, including the type and position of each
    # forwarded user argument. No arbitrary code may enter its body.
    names = []
    yield from ('(', '|')
    for i, typ in enumerate(program.callables[site.target]):
        if i:
            yield ','
        name = f'{program.prefix}p{i}'
        names.append(name)
        yield name
        if typ and site.target not in program.external:
            yield ':'
            yield from flatten(lex(typ))
    yield from ('|', '{')
    yield from flatten(lex(program.source[site.node.start:site.callback_end]))
    yield '('
    for i, name in enumerate(names + receivers):
        if i:
            yield ','
        yield name
    yield from (')', '}', ')')


def body(program, fn, uses, bindings):
    # Traverse the original syntax tree, without consulting the emitter's
    # edit list. A subtree without a permitted rewrite is compared verbatim
    # after skipping comments and whitespace.
    callbacks, operations, calls = {}, {}, {}
    for site in fn.sites:
        if site.node.start not in uses:
            continue
        if site.operation:
            operations[site.node.start] = site
        elif site.callback_end is not None:
            callbacks[site.node.start] = site
        else:
            calls[site.args.start] = uses[site.node.start]

    def walk(nodes):
        i = 0
        while i < len(nodes):
            node = nodes[i]
            if (node.text == 'handle' and word(nodes, i+1) == '{'
                    and word(nodes, i+2) == 'with' and word(nodes, i+3) == '{'
                    and (nodes[i+1].start in bindings or not nodes[i+3].kids)):
                block = nodes[i+1]
                yield '{'
                yield from bindings.get(block.start, ())
                yield '{'
                yield from walk(block.kids)
                yield from ('}', '}')
                i += 4
                continue
            if node.start in operations:
                site = operations[node.start]
                yield from flatten(lex(program.trait_path(fn.name, site.target)))
                yield from ('::', site.operation, '(')
                yield from uses[node.start]
                if site.args.kids:
                    yield ','
                    yield from walk(site.args.kids)
                yield ')'
                _, end = path(nodes, i+1)
                i = end + 3
                continue
            if node.start in callbacks:
                yield from callback(program, callbacks[node.start], uses[node.start])
                _, i = path(nodes, i)
                continue
            yield node.text
            if node.text in CLOSE:
                yield from walk(node.kids)
                if node.start in calls:
                    sep = bool(node.kids and node.kids[-1].text != ',')
                    for receiver in calls[node.start]:
                        if sep:
                            yield ','
                        yield receiver
                        sep = True
                yield CLOSE[node.text]
            i += 1

    yield fn.body.text
    yield from walk(fn.body.kids)
    if fn.body.text in CLOSE:
        yield CLOSE[fn.body.text]


def validate(program, emitted, routes, bindings):
    uses = defaultdict(list)
    for route in routes:
        uses[route['offset']].append(route['receiver'])
    functions = list(bodies(emitted))
    if [name for name, _ in functions] != list(program.functions):
        raise Diagnostic(f'{program.crate}: changed free function declarations')
    for name, actual in functions:
        expected = body(program, program.functions[name], uses, bindings)
        for index, (want, got) in enumerate(zip_longest(expected, flatten([actual]))):
            if want != got:
                raise Diagnostic(f'{program.crate}::{name}: body mismatch at token {index+1}: '
                                 f'expected {want!r}, got {got!r}')
