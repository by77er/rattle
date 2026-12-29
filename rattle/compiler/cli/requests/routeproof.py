# SPDX-License-Identifier: Apache-2.0
"""Check scope projections against hidden arguments observed before erasure."""

from pathlib import Path


def sequence(items):
    return '(' + ''.join(item + ' ∷ ' for item in items) + '[])'


def checks(routes):
    # Intern names separately at each site. Only constructor names and natural
    # numbers enter AnTT, even for a projection supplied by an external caller.
    proof = []
    for index, route in enumerate(routes):
        keys, locals_ = {}, {}

        def intern(table, name):
            if not isinstance(name, str) or not name:
                raise ValueError('invalid scope identifier')
            return table.setdefault(name, len(table))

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
        selected = intern(locals_, route['receiver'])
        name = f'lexical_receiver_{index}'
        proof.append(f'pub {name} : receiver_lookup {stack} {key} ≡ some {selected}\n{name} = refl\n')
    if not proof:
        return ''
    return Path(__file__).with_name('Receivers.antt.in').read_text() + '\n'.join(proof)
