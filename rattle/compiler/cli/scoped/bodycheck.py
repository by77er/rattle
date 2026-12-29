# SPDX-License-Identifier: Apache-2.0
"""Check direct elaboration of function bodies and surrounding module items."""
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


def validate_targets(program, fn):
    """Check planned call paths and argument boundaries before deriving routes."""
    # Neither matching receiver lists nor matching output tokens suffice.
    # The emitter copies the original spelling even if site.target points
    # to another function with the same row. Check empty rows as well.
    targets = {}
    for site in fn.sites:
        if not site.operation:
            if site.node.start in targets:
                program.fail(site.node, 'duplicate direct call')
            targets[site.node.start] = site

    def walk(nodes):
        for i, node in enumerate(nodes):
            site = targets.pop(node.start, None)
            if site is not None:
                spelling, end = path(nodes, i)
                if (site.node != node or word(nodes, i-1) in ('.', '::')
                        or site.target != program.resolve(fn.name, spelling)):
                    program.fail(node, 'direct target mismatch')
                if site.callback_end is not None:
                    if site.args != node or site.callback_end != nodes[end-1].end or word(nodes, end) == '(':
                        program.fail(node, 'callback extent mismatch')
                elif word(nodes, end) != '(' or site.args != nodes[end]:
                    program.fail(node, 'direct arguments mismatch')
            if node.kids:
                walk(node.kids)

    if targets:
        walk(fn.body.kids)
    if targets:
        program.fail(fn.body, 'extra direct call')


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
            site = None
            if node.text == 'perform' and NAME.fullmatch(word(nodes, i+1)):
                owner, dot = path(nodes, i+1)
                name = program.resolve(fn.name, owner)
                if program.instances.get(name, name) in program.effects:
                    site = operations.pop(node.start, None)
                    if (not site or site.target != name or word(nodes, dot) != '.'
                            or site.operation != word(nodes, dot+1)
                            or word(nodes, dot+2) != '(' or site.args != nodes[dot+2]):
                        raise Diagnostic(f'{program.crate}::{fn.name}: direct request mismatch at {node.start}')
            if site is not None:
                yield from flatten(lex(program.trait_path(fn.name, site.target)))
                yield from ('::', site.operation, '(')
                yield from uses[node.start]
                if site.args.kids:
                    yield ','
                    yield from walk(site.args.kids)
                yield ')'
                i = dot + 3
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
    if operations:
        raise Diagnostic(f'{program.crate}::{fn.name}: extra direct request')
    if fn.body.text in CLOSE:
        yield CLOSE[fn.body.text]


def members(group):
    # The sole permitted rewrite inside an effect or handler is a missing
    # receiver. In particular, contracts and method bodies stay opaque.
    yield '{'
    nodes = group.kids
    i = 0
    while i < len(nodes):
        if nodes[i].text != 'fn':
            yield from flatten([nodes[i]])
            i += 1
            continue
        params, end = signature(nodes, i)
        yield from flatten(nodes[i:params])
        args = nodes[params].kids
        yield '('
        head = [n.text for n in args[:3]]
        if head[:2] != ['&', 'self'] and head != ['&', 'mut', 'self']:
            yield from ('&', 'self')
            if args:
                yield ','
        yield from flatten(args)
        yield ')'
        yield from flatten(nodes[params+1:end+1])
        i = end + 1
    yield '}'


def header(program, fn, nodes, start, params, end, candidates):
    """Require the original signature plus exactly the resolved handler ABI."""
    keys = sorted(fn.row)
    if not keys:
        yield from flatten(nodes[start:end])
        return

    yield from ('fn', nodes[start+1].text, '<')
    original = nodes[start+3:params-1]  # inside optional generic brackets
    yield from flatten(original)
    for i, key in enumerate(keys):
        if i or (original and original[-1].text != ','):
            yield ','
        yield from (f'{program.type_prefix}{i}', ':')
        yield from flatten(lex(program.trait_path(fn.name, key)))
        if key in program.arguments:
            yield '<'
            for j, argument in enumerate(program.arguments[key]):
                if j:
                    yield ','
                yield argument
            yield '>'
    yield from ('>', '(')
    written = nodes[params].kids
    yield from flatten(written)
    for i, key in enumerate(keys):
        if i or (written and written[-1].text != ','):
            yield ','
        yield from (f'{program.prefix}arg{i}', ':', '&')
        if fn.row[key]:
            yield 'mut'
        yield f'{program.type_prefix}{i}'
    yield ')'
    yield from flatten(nodes[params+1:end])
    if fn.name in candidates:
        yield from flatten(lex(candidates[fn.name], emitted=True))


def surrounding(nodes, source=None, infer_allowances=False):
    """Compare all module tokens outside the separately checked free bodies."""
    erased = {}
    candidates = {}
    if source:
        functions = {fn.params.start: fn for fn in source.functions.values()}
        if infer_allowances:
            # Trust the inference decision, but check its placement and
            # exact text without consulting the emitter's edits.
            from allowances import explain
            candidates = {name: item['clause'] for name, item in explain(source).items()
                          if item['kind'] == 'candidate'}
        for alias, (start, end, _) in source.import_spans.items():
            if source.aliases[alias] in source.instances:
                erased[start] = end

    def items(nodes):
        i = 0
        while i < len(nodes):
            node = nodes[i]
            name = word(nodes, i+1)
            if node.text == 'mod' and word(nodes, i+2) == '{':
                yield from ('mod', name, '{')
                yield from items(nodes[i+2].kids)
                yield '}'
                i += 3
            elif node.text == 'fn' and NAME.fullmatch(name):
                params, end = signature(nodes, i)
                if source:
                    fn = functions[nodes[params].start]
                    yield from header(source, fn, nodes, i, params, end, candidates)
                else:
                    yield from flatten(nodes[i:end])
                yield ('body', name)
                i = end + 1
            elif node.start in erased:
                end = erased[node.start]
                while i < len(nodes) and nodes[i].start < end:
                    i += 1
            elif (source and node.text == 'instance' and NAME.fullmatch(name)
                  and word(nodes, i+2) == ':'
                  and path(nodes, i+3)[0] not in source.suspending):
                # Only direct instance declarations disappear in this stage.
                while nodes[i].text != ';':
                    i += 1
                i += 1
            elif (source and node.text in ('effect', 'handler') and NAME.fullmatch(name)
                  and word(nodes, i-1) not in ('suspend', '::', 'use')):
                while nodes[i].text != '{':
                    yield nodes[i].text
                    i += 1
                yield from members(nodes[i])
                i += 1
            else:
                yield from flatten([node])
                i += 1
    yield from items(nodes)


def validate(program, emitted, routes, bindings, *, infer_allowances=False):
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

    context = surrounding(program.nodes, program, infer_allowances)
    for index, (want, got) in enumerate(zip_longest(context, surrounding(emitted)), 1):
        if want != got:
            raise Diagnostic(f'{program.crate}: declaration mismatch at token {index}: '
                             f'expected {want!r}, got {got!r}')
