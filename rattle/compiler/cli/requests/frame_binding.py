# SPDX-License-Identifier: Apache-2.0
"""Reconstruct the recovery layout from typed bodies, independently of MIR."""
from collections import defaultdict
from pathlib import Path

from frame_plan import check, layout, nat, reconstruct


def frames(text):
    lines = text.splitlines()
    check(lines and lines[0] == 'coroutines\t1', 'expected version 1')
    entries = {}
    for line in lines[1:]:
        tag, owner, *values = line.split('\t')
        creator = nat(owner)
        if tag == 'frame':
            check(creator not in entries, 'duplicate creator')
            entries[creator] = defaultdict(list)
        check(creator in entries, 'missing creator')
        entries[creator][tag].append(values)
    return entries


def chain(items):
    return '(' + ' ∷ '.join([*items, '[]']) + ')'


def certificate(poll, frame):
    sites = frame.transfers
    witnesses = []
    for state in sorted(sites, reverse=True):
        child, polled, dest, homes = sites[state]
        saved = chain(f'{mode} {v} {field}' for mode,v,field in homes)
        witnesses.append(f'some (recovery_at {state} {child} {polled} {dest} {saved})')
    initial = chain(f'{mode} {v} {field}' for mode,v,field in frame.initial_homes)
    targets = [poll] if frame.destructor is None else [poll, frame.destructor]
    prefix = ''.join(f"""pub initial_{target} : initial_restore (executable_program.functions {target}) {initial} ≡ true
initial_{target} = refl
""" for target in targets)
    return prefix + f'''pub binding_{poll} : linked_bindings (executable_program.functions {poll}) ≡ some {chain(witnesses)}
binding_{poll} = refl
'''


def checked_frames(records, names):
    result = {}
    for creator, rows in records.items():
        [header] = rows['frame']
        _, poll, finish, drop, *_ = header
        check(creator in names, 'missing constructor')
        path = names[creator] + '::future::'
        check(names.get(nat(poll)) == path+'impl-Future::poll', 'wrong poll')
        check(names.get(nat(finish)) == path+'impl-Future::finish', 'wrong finish')
        check(len(header) == 11, 'missing method identity')
        nat(header[-1])
        if drop != '-':
            check(drop == header[-1], 'incorrect drop method')
            check(names.get(nat(drop)) == path+'impl-Drop::drop', 'wrong cleanup')
        else:
            check(path+'impl-Drop::drop' not in names.values(), 'unexpected linear cleanup')
        check(nat(poll) not in result, 'duplicate poll')
        result[nat(poll)] = reconstruct(rows)
    expected = {key for key, path in names.items() if path.endswith('::future::impl-Future::poll')}
    check(expected == set(result), 'typed and emitted poll sets differ')
    return result


def load(projections):
    import frame_methods
    paths = list(projections)
    frame_methods.check(Path(__file__).resolve().parents[3],
                        [p.with_suffix('.frames') for p in paths])
    result = {}
    for path in paths:
        names = {nat(key):name for tag, key, name in
                 (line.split('\t') for line in path.read_text().splitlines() if line.startswith('fn\t'))}
        current = checked_frames(frames(path.with_suffix('.frames').read_text()), names)
        check(not result.keys() & current.keys(), 'duplicate poll across crates')
        result.update(current)
    return result


def route_owners(typed, routes, names):
    """Resolve handler operands by absolute span within the defining function."""
    owners = {}
    if typed is None:
        return owners
    sites = {}
    for poll, frame in typed.items():
        root = names[frame.root]
        for site in frame.sites:
            key = root, *site.span
            # An ordinary macro can legitimately expand one token into
            # several awaits. Only a scoped operand needs a unique owner.
            sites[key] = str(poll) if key not in sites else None
    for index, route in enumerate(routes):
        if not route.get('suspension') or route['elided'] or route['target'] is None:
            continue
        root = route['crate'] + '::' + route['function']
        span = route.get('await_bytes', [])
        check(len(span) == 2 and all(type(n) is int for n in span), 'missing await location')
        key = root, *span
        check(key in sites, 'operand has no typed await')
        check(sites[key] is not None, 'ambiguous await inside function')
        owners[index] = sites[key]
    return owners
