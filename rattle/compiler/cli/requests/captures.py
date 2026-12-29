# SPDX-License-Identifier: Apache-2.0
"""Connect a borrowed adapter's receiver operand to its closure initializer."""
from collections import defaultdict
from pathlib import Path
import re

from certify import natural
from routeproof import installation, lookup_mir, qualified, sequence


def checks(routes, rows, events):
    # A callback with several hidden arguments has just one closure.
    source = defaultdict(lambda: defaultdict(list))
    for index, route in enumerate(routes):
        if route['callback'] and not route['mixed']:
            parent = qualified(route['crate'], route['function'])
            source[parent][route['offset']].append((index, route))
    if not source:
        return ''

    functions, types = {}, {}
    arguments, locals_ = defaultdict(dict), defaultdict(dict)
    for tag, *fields in rows:
        if tag in ('fn', 'local_type'):
            identity, path = fields
            table = functions if tag == 'fn' else types
            table[path] = str(natural(int(identity)))
        elif tag == 'arg':
            owner, slot, name = fields
            arguments[owner][name] = natural(int(slot))
        elif tag == 'local':
            owner, slot, offset, name = fields
            if installation(name):
                if name in locals_[owner]:
                    raise ValueError('duplicate handler local in callback parent')
                locals_[owner][name] = (natural(int(slot)), int(offset))

    targets = {functions[qualified(r['crate'], r['target'])]
               for sites in source.values() for group in sites.values() for _, r in group}
    adapters = defaultdict(dict)
    for path, owner in functions.items():
        match = re.fullmatch(r'(.+)::closure-(\d+)::(Fn(?:Mut|Once)?)::call(?:_mut|_once)?', path)
        if not match or match[1] not in source:
            continue
        parent, ordinal, mode = match.groups()
        for kind, target, args in events[owner]:
            if kind == 'call' and target in targets:
                if int(ordinal) in adapters[parent]:
                    raise ValueError(f'{path}: expected one scoped adapter call')
                adapters[parent][int(ordinal)] = (owner, mode, target, len(args))

    proof = []
    for parent, sites in source.items():
        owner = functions[parent]
        by_ordinal = adapters[parent]
        if len(by_ordinal) != len(sites):
            raise ValueError(f'{parent}: callback count disagrees with linked projection')
        for offset, ordinal in zip(sorted(sites), sorted(by_ordinal), strict=True):
            child, mode, target, arity = by_ordinal[ordinal]
            # FnOnce can consume its environment instead of borrowing it.
            if mode == 'FnOnce':
                continue
            key = types[f'{parent}::closure-{ordinal}']
            stops = sequence(str(n) for n, _ in locals_[owner].values())
            for index, route in sites[offset]:
                position = arity + route['slot']
                if target != functions[qualified(route['crate'], route['target'])] or not 0 <= position < arity:
                    raise ValueError(f'{parent}: incorrect adapter target or argument')
                term, _ = lookup_mir(route, arguments[owner], locals_[owner])
                name = f'captured_receiver_{index}'
                proof.append(f'pub {name} : linked_capture {stops} (executable_program.functions {owner}) '
                             f'(executable_program.functions {child}) {key} {target} {position} ≡ {term}\n'
                             f'{name} = refl\n')
    if not proof:
        return ''
    return Path(__file__).with_name('Captures.antt.in').read_text() + '\n'.join(proof)
