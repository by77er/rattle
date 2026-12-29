# SPDX-License-Identifier: Apache-2.0
"""The per-creator typed plan consumed by scoped and ordinary poll checks.

All type, lifetime, variable, point and place indices are creator-local.
The solver's live set is a static join. Cleanup ranges select body code,
including branches, rather than predicting an execution order.
"""
from dataclasses import dataclass


def check(condition, message):
    if not condition:
        raise ValueError('coroutine inventory: ' + message)


def nat(word):
    check(word.isascii() and word.isdecimal() and str(int(word)) == word, 'invalid index')
    return int(word)


def indexed(rows):
    result = []
    for key, *values in rows:
        check(nat(key) == len(result), 'missing or duplicate index')
        result.append(values)
    return result


def storage(rows):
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

    def homes_of(kept):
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
        return tuple(homes)

    check(fields[:count] == [[v] for v in range(count)], 'invalid parameter order')
    initial = homes_of(list(range(count)))
    result = {}
    for row in rows['await']:
        state, point, lo, hi, dest, child, polled, witness, a, b, *kept = map(nat, row)
        check(state not in result and state > 0, 'duplicate or reserved label')
        check(lo <= hi and a <= b <= nat(end), 'invalid source or cleanup range')
        check(max(dest, child, polled) < len(variables), 'unknown await local')
        result[state] = (child+2, polled+2, dest+2, list(homes_of(kept)))
    check(set(result) == set(range(1,len(result)+1)), 'missing label')
    return initial, result


def layout(rows):
    return storage(rows)[1]


@dataclass(frozen=True)
class Local:
    type_id: int
    home: str
    mutable: bool
    pinned: bool


@dataclass(frozen=True)
class Suspension:
    label: int
    point: int
    span: tuple[int, int]
    expansion: tuple[int, int] | None
    child: int
    polled: int
    destination: int
    reply_type: int
    witness: int
    cleanup: tuple[int, int]
    lifetimes: tuple[int, ...]
    # Each tuple records the storage mode, MIR local and physical field.
    homes: tuple[tuple[str, int, int], ...]


@dataclass(frozen=True)
class Frame:
    root: int
    poll: int
    finish: int
    destructor: int | None
    drop_id: int
    parameters: int
    initial_homes: tuple[tuple[str, int, int], ...]
    initial_cleanup: tuple[int, int]
    path_sensitive: bool
    locals: tuple[Local, ...]
    flags: tuple[int, ...]
    loan_origins: tuple[tuple[int, int], ...]
    sites: tuple[Suspension, ...]

    @property
    def completed(self):
        return len(self.sites) + 1

    @property
    def transfers(self):
        return {s.label: (s.child+2, s.polled+2, s.destination+2, s.homes) for s in self.sites}


def boolean(value):
    check(value in ('true', 'false'), 'invalid boolean')
    return value == 'true'


def reconstruct(rows):
    header, = rows['frame']
    root, poll, finish, drop, origin, frame_type, poll_type, params, start, end, reserved = header
    check(len(rows['solution']) == 1, 'missing or ambiguous lifetime solution')
    (sensitive, count), = rows['solution']
    bound = nat(count)
    types = indexed(rows['ty'])
    for head, lifetimes, *children in types:
        check(all(nat(t) < len(types) for t in children), 'unknown child type')
    check(max(nat(frame_type), nat(poll_type)) < len(types), 'missing frame type')
    variables = tuple(Local(nat(t), home, boolean(m), boolean(p))
                      for t, home, m, p in indexed(rows['var']))
    check(all(v.type_id < len(types) for v in variables), 'unknown local type')
    check(nat(params) <= len(variables) and nat(start) <= nat(end), 'invalid constructor')
    flags = tuple(nat(place) for place, in indexed(rows['flag']))
    origins = tuple((nat(point), nat(local)) for point, local in rows['loan'])
    check(all(p < nat(end) and i < bound for p,i in origins), 'unknown loan origin')
    check(len({p for p,_ in origins}) == len(origins), 'repeated loan origin')
    waiting = {}
    for point, label, *loans in rows['alive']:
        key = nat(point), nat(label)
        live = tuple(map(nat, loans))
        check(key not in waiting, 'duplicate lifetime join')
        check(len(set(live)) == len(live) and all(i < bound for i in live), 'invalid live lifetimes')
        waiting[key] = live
    traces = {}
    for trace in rows['origin']:
        state, at, lo, hi = map(nat, trace)
        check(origin == 'expansion' and (state, at) not in traces and lo < hi, 'bad macro origin')
        traces[state, at] = lo, hi
    initial, transfers = storage(rows)
    sites = []
    for row in rows['await']:
        label, point, lo, hi, dest, child, polled, witness, a, b, *_ = map(nat, row)
        check(point < nat(end) and witness < len(types), 'invalid point or method witness')
        check((point,label) in waiting, 'unmatched lifetime join')
        span, expansion = (lo, hi), None
        if origin == 'expansion':
            check((label, point) in traces, 'missing macro origin')
            span, expansion = traces.pop((label, point)), span
        sites.append(Suspension(label, point, span, expansion, child, polled, dest, variables[dest].type_id,
                                witness, (a,b), waiting.pop((point,label)), tuple(transfers[label][3])))
    check(not waiting, 'extra lifetime join')
    check(not traces, 'extra macro origin')
    return Frame(nat(root), nat(poll), nat(finish), None if drop == '-' else nat(drop), nat(reserved),
                 nat(params), initial, (nat(start), nat(end)), boolean(sensitive), variables, flags,
                 origins, tuple(sorted(sites, key=lambda s:s.label)))
