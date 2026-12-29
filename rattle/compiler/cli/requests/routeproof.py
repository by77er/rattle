# SPDX-License-Identifier: Apache-2.0
"""Check lexical choices, and follow parameter receivers to linked operands."""

from collections import defaultdict
from functools import cache
from pathlib import Path
import re


def installation(name):
    return re.fullmatch(r"rattle_(?:scope|direct)_[0-9]+", name) is not None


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


def lookup_mir(route, params, bindings):
    params = dict(params)
    for local, (number, _) in bindings.items():
        if number < 0 or number in params.values() or local in params:
            raise ValueError('ambiguous handler local')
        params[local] = number
    if route['receiver'] not in {local for _, _, local in route['frames'][-1]}:
        label = route['receiver']
        if label not in bindings or bindings[label][1] != route.get('binding_byte'):
            raise ValueError('missing or misplaced handler local in linked projection')
    if route['receiver'] not in params:
        raise ValueError('missing handler parameter in linked projection')
    return lookup(route, params)


def match_order(plan, actual, expected, failure):
    """Return call ordinals for whole sites in evaluation order.

    A boolean match may list false before true. MIR visits true first.
    Allow the two complete alternatives to trade places, preserving all
    ordering inside each arm and between the condition and its siblings.
    Never choose an operand independently of the rest of its call.
    """
    @cache
    def match(nodes, start):
        result = []
        for node in nodes:
            offset = start + len(result)
            if isinstance(node, int):
                if node not in actual:
                    continue
                if offset >= len(expected) or actual[node] != expected[offset]:
                    return None
                result.append(node)
            else:
                yes, no = node
                for first, second in ((yes, no), (no, yes)):
                    left = match(first, offset)
                    if left is not None:
                        right = match(second, offset + len(left))
                        if right is not None:
                            result.extend(left)
                            result.extend(right)
                            break
                else:
                    return None
        return tuple(result)

    result = match(tuple(plan), 0)
    if result is None or len(result) != len(expected) or len(actual) != len(result) or set(result) != actual.keys():
        raise ValueError(failure)
    return result


def links(routes, rows, events, plans):
    """Match direct receiver arguments to ordered whole calls."""
    functions, methods, arguments = {}, {}, defaultdict(dict)
    installed = defaultdict(dict)
    for tag, *fields in rows:
        if tag == 'fn':
            functions[fields[1]] = str(int(fields[0]))
        elif tag == 'impl':
            methods[fields[0]] = fields[1]
        elif tag == 'local':
            owner, slot, offset, label = fields
            if installation(label):
                if label in installed[owner]:
                    raise ValueError('ambiguous handler declaration')
                installed[owner][label] = (int(slot), int(offset))
        elif tag == 'arg':
            owner, slot, label = fields
            arguments[owner][label] = int(slot)

    sites, proof = defaultdict(dict), []
    for index, route in enumerate(routes):
        # Coroutine conversion and closure capture can relocate the receiver
        # into an aggregate. The projection has no local names for fields.
        if (route['mixed'] and not route.get('ordinary')) or route['callback']:
            continue
        crate, slot = route['crate'], route['slot']
        owner = functions[qualified(crate, route['function'])]
        bindings = installed[owner]
        term, selected = lookup_mir(route, arguments[owner], bindings)
        destination = qualified(crate, route['target'])
        if slot == 0:
            destination += '::' + route['method']
        else:
            destination = functions[destination]
        site = route['call_order']
        target, slots = sites[owner].setdefault(site, (destination, {}))
        if target != destination or slot in slots:
            raise ValueError(f'missing linked handler argument for {destination} in {owner}')
        slots[slot] = index, term, selected

    for owner, calls in sites.items():
        layout, expected = {}, []
        ordered = [calls[key] for key in sorted(calls)]
        for target, slots in ordered:
            if layout.setdefault(target, tuple(slots)) != tuple(slots):
                raise ValueError(f'inconsistent handler arguments for {target} in {owner}')
            expected.append((target, tuple(f'v{i}' for _, _, i in slots.values())))
        actual = {}
        failure = f'missing linked handler argument or wrong call order in {owner}'
        for ordinal, (kind, target, args) in enumerate(events[owner]):
            if kind == 'call' and target not in layout:
                target = methods.get(target)
            if target in layout:
                if any(not -len(args) <= slot < len(args) for slot in layout[target]):
                    raise ValueError(failure)
                actual[ordinal] = target, tuple(args[slot] for slot in layout[target])

        bindings = installed[owner]
        stops = sequence(str(n) for n, _ in bindings.values())
        ordinals = match_order(plans[owner], actual, expected, failure)
        for ordinal, (_, slots) in zip(ordinals, ordered, strict=True):
            arity = len(events[owner][ordinal][2])
            for slot, (index, term, selected) in slots.items():
                position = arity + slot if slot < 0 else slot
                if routes[index]['receiver'] in bindings:
                    name = f'installed_receiver_{index}'
                    proof.append(f'pub {name} : defined_before (executable_program.functions {owner}) '
                                 f'{selected} {ordinal} ≡ true\n{name} = refl\n')
                name = f'linked_receiver_{index}'
                proof.append(f'pub {name} : linked_origin {stops} (executable_program.functions {owner}) '
                             f'{ordinal} {position} ≡ {term}\n{name} = refl\n')
    return '\n'.join(proof)
