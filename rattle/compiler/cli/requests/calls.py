# SPDX-License-Identifier: Apache-2.0
"""Check projected call locations and argument locals against the quoted MIR."""
from collections import defaultdict
from pathlib import Path

from certify import natural


def number(token):
    return natural(int(token))


def chain(values):
    return '(' + ' ∷ '.join([*values, '[]']) + ')'


def checks(rows):
    functions = set()
    slots = {}
    bodies = defaultdict(dict)
    for tag, *fields in rows:
        if tag == 'fn':
            functions.add(number(fields[0]))
        elif tag == 'op':
            name, trait, slot = fields
            identity = number(trait), number(slot)
            if slots.setdefault(name, identity) != identity:
                raise ValueError(f'conflicting trait slot for {name}')
        elif tag == 'flow':
            owner, index, instruction = fields
            table = bodies[number(owner)]
            index = number(index)
            if instruction == 'body':
                if index in table:
                    raise ValueError('duplicate body in call projection')
                table[index] = []
            else:
                table[index].append(instruction.split())

    if not functions or functions != set(bodies):
        raise ValueError('incomplete function list in call projection')

    def walk(table, index):
        if index not in table:
            raise ValueError('missing or reused body in call projection')
        for op, *xs in table.pop(index):
            if op in ('call', 'request'):
                dest, name, *args = xs
                result = number(dest.removeprefix('v'))
                locals_ = chain(f'some {number(v[1:])}' if v.startswith('v') else 'none' for v in args)
                if op == 'call':
                    yield f'named_call {result} {number(name)} {locals_}'
                else:
                    trait, slot = slots[name]
                    yield f'trait_call {result} {trait} {slot} {locals_}'
                continue
            if op == 'switch':
                children = dict.fromkeys(number(key.split(':')[1]) for key in xs[1:])
            elif op == 'if':
                children = list(map(number, xs[1:]))
            elif op in ('block', 'storage'):
                children = [number(xs[-1])]
            else:
                continue
            for inner in children:
                yield 'entering'
                yield from walk(table, inner)
                yield 'leaving'

    output = [Path(__file__).with_name('Calls.antt.in').read_text()]
    for owner, table in bodies.items():
        trace = chain(walk(table, 0))
        if table:
            raise ValueError('unvisited body in call projection')
        output.append(f'''pub sites_{owner} :
    linked_calls (executable_program.functions {owner}) ≡ some {trace}
sites_{owner} = refl
''')
    return '\n'.join(output)
