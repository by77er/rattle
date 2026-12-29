# SPDX-License-Identifier: Apache-2.0
"""Reconstruct the recovery layout from typed bodies, independently of MIR."""
from collections import defaultdict
from pathlib import Path


def check(condition, message):
    if not condition:
        raise ValueError('coroutine inventory: ' + message)


def nat(word):
    check(word.isascii() and word.isdecimal() and str(int(word)) == word, 'invalid index')
    return int(word)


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


def indexed(rows):
    result = []
    for key, *values in rows:
        check(nat(key) == len(result), 'missing or duplicate index')
        result.append(values)
    return result


def layout(rows):
    [header] = rows['frame']
    root, poll, finish, drop, origin, frame_ty, poll_ty, params, start, end, drop_id = header
    check(origin in ('source', 'expansion'), 'invalid origin')
    count = nat(params)
    variables = indexed(rows['var'])
    places = indexed(rows['place'])
    fields = [[nat(v)] for v, in indexed(rows['field'])]
    shared = [[nat(v) for v in members] for _, *members in indexed(rows['shared'])]
    members = {v for group in fields + shared for v in group}
    check(all(v < len(variables) for v in members), 'unknown frame variable')
    flags = {}
    for i, (place,) in enumerate(indexed(rows['flag'])):
        check(nat(place) < len(places), 'unknown flag place')
        variable = nat(places[nat(place)][0])
        if variable in members:
            flags[len(variables) + i] = variable
    # lower/src/emitter/frame.rt numbers fields from one. Parameter
    # storage keeps constructor order, even when slots are shared.
    slots = {}
    for i, group in enumerate(fields + [[v] for v in flags] + shared):
        physical = 1 + (group[0] if group and group[0] < count else i)
        for v in group:
            # body::Slots keeps the first occurrence, including a parameter
            # whose field is later reused by a shared slot.
            slots.setdefault(v, physical)
    result = {}
    for row in rows['await']:
        state, point, lo, hi, dest, child, polled, witness, a, b, *kept = map(nat, row)
        check(state not in result and state > 0, 'duplicate or reserved label')
        check(lo <= hi and a <= b <= nat(end), 'invalid source or cleanup range')
        check(max(dest, child, polled) < len(variables), 'unknown await local')
        check(len(set(kept)) == len(kept) and set(kept) <= members, 'invalid kept variables')
        live = set(kept)
        kept.extend(flag for flag, v in flags.items() if v in live)
        check(len({slots[v] for v in kept}) == len(kept), 'aliased live fields')
        homes = []
        for v in kept:
            home = 'InLocal' if v in flags else variables[v][1]
            check(home in ('InFrame', 'InLocal', 'OnStack'), 'unsupported storage')
            # Locals 0 and 1 hold the frame and the context.
            homes.append(('resident' if home == 'InFrame' else 'spill', v+2, slots[v]))
        result[state] = (child+2, polled+2, dest+2, homes)
    check(set(result) == set(range(1,len(result)+1)), 'missing label')
    return result


def chain(items):
    return '(' + ' ∷ '.join([*items, '[]']) + ')'


def certificate(poll, rows):
    sites = layout(rows)
    witnesses = []
    for state in sorted(sites, reverse=True):
        child, polled, dest, homes = sites[state]
        saved = chain(f'{mode} {v} {field}' for mode,v,field in homes)
        witnesses.append(f'some (recovery_at {state} {child} {polled} {dest} {saved})')
    return f'''pub binding_{poll} : linked_bindings (executable_program.functions {poll}) ≡ some {chain(witnesses)}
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
        result[nat(poll)] = rows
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
    for poll, records in typed.items():
        header, = records['frame']
        root = names[nat(header[0])]
        for label, point, lo, hi, *_ in records['await']:
            key = root, nat(lo), nat(hi)
            check(key not in sites, 'ambiguous await inside function')
            sites[key] = str(poll)
    for index, route in enumerate(routes):
        if not route.get('suspension') or route['elided'] or route['target'] is None:
            continue
        root = route['crate'] + '::' + route['function']
        span = route.get('await_bytes', [])
        check(len(span) == 2 and all(type(n) is int for n in span), 'missing await location')
        key = root, *span
        check(key in sites, 'operand has no typed await')
        owners[index] = sites[key]
    return owners
