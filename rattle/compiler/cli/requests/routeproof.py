# SPDX-License-Identifier: Apache-2.0
"""Check lexical choices, and follow parameter receivers to linked operands."""

from collections import defaultdict
from pathlib import Path


def sequence(items):
    return '(' + ''.join(item + ' ∷ ' for item in items) + '[])'


def lookup(route, parameters=None):
    # Only constructors and naturals enter AnTT. For the linked check,
    # reserve the actual MIR parameter numbers before numbering local handlers.
    keys, locals_ = {}, dict(parameters or {})

    def intern(table, name):
        if not isinstance(name, str) or not name:
            raise ValueError('invalid scope identifier')
        if name not in table:
            table[name] = max(table.values(), default=-1) + 1
        return table[name]

    def binding(entry):
        key, alias, local = entry
        i = intern(keys, key)
        if alias is None:
            return f'scope_local {i} {intern(locals_, local)}'
        if local is not None:
            raise ValueError('ambiguous forwarding')
        return f'scope_forward {i} {intern(keys, alias)}'

    stack = sequence(sequence(binding(e) for e in frame) for frame in route['frames'])
    key = intern(keys, route['key'])
    return f'receiver_lookup {stack} {key}', intern(locals_, route['receiver'])


def checks(routes):
    if not routes:
        return ''
    proof = [Path(__file__).with_name('Receivers.antt.in').read_text()]
    for index, route in enumerate(routes):
        term, selected = lookup(route)
        name = f'lexical_receiver_{index}'
        proof.append(f'pub {name} : {term} ≡ some {selected}\n{name} = refl\n')
    return '\n'.join(proof)


def qualified(crate, path):
    if path.startswith('crate::'):
        return crate + path[5:]
    return path if '::' in path else crate + '::' + path


def links(routes, rows, events):
    """Match direct parameter uses injectively, independently of block order."""
    functions, methods, arguments = {}, {}, defaultdict(dict)
    for tag, *fields in rows:
        if tag == 'fn':
            functions[fields[1]] = str(int(fields[0]))
        elif tag == 'impl':
            methods[fields[0]] = fields[1]
        elif tag == 'arg':
            owner, slot, label = fields
            arguments[owner][label] = int(slot)

    used, proof = set(), []
    for index, route in enumerate(routes):
        # Coroutine conversion and closure capture can relocate the receiver
        # into an aggregate. The projection has no local names for fields.
        if route['mixed'] or route['callback']:
            continue
        crate, slot = route['crate'], route['slot']
        owner = functions[qualified(crate, route['function'])]
        params = arguments[owner]
        if route['receiver'] not in {local for _, _, local in route['frames'][-1]}:
            continue
        if route['receiver'] not in params:
            raise ValueError('missing handler parameter in linked projection')
        term, selected = lookup(route, params)
        destination = qualified(crate, route['target'])
        if slot == 0:
            destination += '::' + route['method']
        else:
            destination = functions[destination]
        for ordinal, (kind, target, args) in enumerate(events[owner]):
            actual = methods.get(target, target) if kind == 'call' and slot == 0 else target
            position = len(args) + slot if slot < 0 else slot
            token = owner, ordinal, position
            if (actual == destination and 0 <= position < len(args)
                    and args[position] == f'v{selected}' and token not in used):
                used.add(token)
                break
        else:
            raise ValueError(f'missing linked handler argument for {destination} in {owner}')
        name = f'linked_receiver_{index}'
        proof.append(f'pub {name} : linked_origin (executable_program.functions {owner}) '
                     f'{ordinal} {position} ≡ {term}\n{name} = refl\n')
    return '\n'.join(proof)
