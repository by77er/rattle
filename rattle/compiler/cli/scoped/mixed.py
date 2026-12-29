# SPDX-License-Identifier: Apache-2.0
"""Relocate ordinary direct arguments through suspension lowering."""

import re

from lower import Diagnostic, NAME, lex, word
from receivers import observed


def macro_ranges(nodes):
    # branches! may introduce closures even in an ordinary function.
    for i, node in enumerate(nodes):
        if node.kids and word(nodes, i-1) == '!' and NAME.fullmatch(word(nodes, i-2)):
            yield node.start, node.end
        else:
            yield from macro_ranges(node.kids)


def relocate(offset, edits):
    delta = 0
    for start, end, replacement in edits:
        if start > offset:
            break
        if offset < end:
            raise Diagnostic('suspension edit removes an ordinary receiver')
        delta += len(replacement) - (end - start)
    return offset + delta


def link(direct, suspended, code):
    if not direct.routes:
        return
    identifier = re.compile(re.escape(direct.prefix) + r'(?:arg)?[0-9]+')
    nodes = lex(suspended.source, emitted=True)
    # Hidden arguments cannot be paired by ordinal after suspension:
    # handler arms may be emitted in a different order. Relocate each
    # unchanged token through the actual non-overlapping edit intervals.
    before = list(observed(nodes, identifier))
    after = {e[-1]: e for e in observed(lex(code, emitted=True), identifier)}
    declarations = {e[1]: e for e in before if e[0] == 'bind'}
    excluded = list(macro_ranges(nodes))
    for fn in suspended.functions.values():
        excluded.extend((s.start.start, s.end.end) for s in fn.plan.scopes)

    def check(event):
        at = relocate(event[-1], suspended.output_edits)
        if at not in after or after[at][:-1] != event[:-1]:
            raise Diagnostic('suspension changed an ordinary receiver')
        return at

    uses = (e for e in before if e[0] == 'use')
    for route, event in zip(direct.routes, uses, strict=True):
        # A closed row can still contain a suspended child or macro.
        # A use in such a child belongs to its closure, not to this body.
        fn = suspended.functions.get(route['function'])
        at = event[-1]
        if 'binding_byte' in route:
            route['direct_binding_byte'] = route.pop('binding_byte')
        if (route['callback'] or fn is None or fn.plan.row
                or any(a <= at < b for a, b in excluded)):
            continue
        if not fn.body.start < at < fn.body.end:
            raise Diagnostic('ordinary receiver moved to a different function')
        check(event)
        if 'direct_binding_byte' in route:
            pos = check(declarations[route['receiver']])
            route['binding_byte'] = len(code[:pos].encode('utf-8'))
        route['ordinary'] = True
