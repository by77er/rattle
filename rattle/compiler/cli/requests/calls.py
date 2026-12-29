# SPDX-License-Identifier: Apache-2.0
"""Check projected call locations and argument locals against the quoted MIR."""
from collections import defaultdict
from pathlib import Path

from certify import natural
import routeproof
import frame_binding


def number(token):
    return natural(int(token))


def chain(values):
    return '(' + ' ∷ '.join([*values, '[]']) + ')'


def checks(rows, routes=(), *, typed=None):
    functions = set()
    polls = {}
    names = {}
    slots = {}
    bodies = defaultdict(dict)
    for tag, *fields in rows:
        if tag == 'fn':
            functions.add(number(fields[0]))
            if fields[1].endswith("::future::impl-Future::poll"):
                polls[number(fields[0])] = fields[1].removesuffix('::impl-Future::poll')
            if fields[1] in names:
                raise ValueError(f'duplicate projected function {fields[1]}')
            names[fields[1]] = number(fields[0])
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

    events = defaultdict(list)
    plans = defaultdict(list)
    installed = defaultdict(set)
    for row in rows:
        if row[0] == 'local' and routeproof.installation(row[4]):
            installed[number(row[1])].add('v' + row[2])

    import portproof
    owners = frame_binding.route_owners(typed, routes, {k:v for v,k in names.items()})
    suspended = portproof.Parameters(rows, routes)
    for index, route in suspended.uses:
        if index in owners and suspended.ids(route)[1] != owners[index]:
            raise ValueError('incoming port is used outside its typed poll')
    for key, indices in suspended.stops.items():
        installed[number(key)].update(f'v{i}' for i in indices)

    def walk(table, index, plan):
        origins = {}
        if index not in table:
            raise ValueError('missing or reused body in call projection')
        for op, *xs in table.pop(index):
            if op in ('set', 'kill'):
                dest = number(xs[0].removeprefix('v'))
                if op == 'set' and len(xs) == 2 and xs[1].startswith('v') and xs[1][1:].isdigit():
                    # Stop at an installed handler, even when it is a
                    # reborrow of another variable with the same type.
                    if xs[0] not in installed[owner]:
                        origins[xs[0]] = origins.get(xs[1], xs[1])
                    yield f'local_flow {dest} {number(xs[1][1:])}'
                else:
                    origins.pop(xs[0], None)
                    yield f'local_kill {dest}'
                continue
            if op in ('call', 'request'):
                dest, name, *args = xs
                if routes:
                    plan.append(len(events[str(owner)]))
                    events[str(owner)].append((op, name, [origins.get(a, a) for a in args]))
                origins.pop(dest, None)
                result = number(dest.removeprefix('v'))
                locals_ = chain(f'some {number(v[1:])}' if v.startswith('v') else 'none' for v in args)
                if op == 'call':
                    yield f'named_call {result} {number(name)} {locals_}'
                else:
                    trait, slot = slots[name]
                    yield f'trait_call {result} {trait} {slot} {locals_}'
                continue
            origins.clear()
            if op == 'opaque' and xs[:1] == ['loop']:
                _, body = xs
                yield 'entering_loop'
                yield from walk(table, number(body), plan)
                yield 'leaving'
                continue
            if op == 'switch':
                children = dict.fromkeys(number(key.split(':')[1]) for key in xs[1:])
            elif op == 'if':
                children = list(map(number, xs[1:]))
            elif op in ('block', 'storage'):
                children = [number(xs[-1])]
            else:
                # store, forget, exit, return, stop and opaque. The latter
                # includes label 0 at the start of an unexpanded poll.
                yield 'local_barrier'
                continue
            arms = []
            for inner in children:
                yield 'entering'
                child = [] if op == 'if' else plan
                yield from walk(table, inner, child)
                if op == 'if':
                    arms.append(tuple(child))
                yield 'leaving'
            if arms:
                plan.append(tuple(arms))

    output = [Path(__file__).with_name('Calls.antt.in').read_text()]
    if typed is not None and set(typed) != set(polls):
        raise ValueError("incomplete typed coroutine inventory")
    if polls:
        for template in ('SiteInventory.antt.in', 'ResumeInventory.antt.in',
                         'CancelInventory.antt.in', 'Binding.antt.in'):
            output.append(Path(__file__).with_name(template).read_text())
    for owner, table in bodies.items():
        trace = chain(walk(table, 0, plans[str(owner)]))
        if table:
            raise ValueError('unvisited body in call projection')
        if owner in polls:
            output.append(f'''pub typed_{owner} :
    inventory_typed (linked_inventory executable_program {owner}) ≡ true
typed_{owner} = refl
pub resumes_{owner} : linked_resumes (executable_program.functions {owner})
resumes_{owner} = (refl, refl)
''')
            drop = polls[owner] + '::impl-Drop::drop'
            if typed is not None:
                frame = typed[owner]
                creator = names[polls[owner].removesuffix('::future')]
                output.append(frame_binding.certificate(owner, frame))
                output.append(f"""pub entry_{owner} : linked_entry (executable_program.functions {creator}) (executable_program.functions {owner}) (executable_program.functions {frame.finish}) {frame.parameters}
entry_{owner} = (refl, refl, refl, refl, refl, refl, refl)
""")
            if typed is not None and typed[owner].destructor is None:
                absent = typed[owner].drop_id
                output.append(f'''pub linear_{owner} : executable_program.functions {absent} ≡ none
linear_{owner} = refl
''')
            else:
                ctor = polls[owner].removesuffix('::future')
                if drop not in names or ctor not in names:
                    raise ValueError(f'missing constructor or cleanup for {ctor}')
                output.append(f'''pub cleanup_{owner} :
    linked_cleanup (executable_program.functions {owner}) (executable_program.functions {names[drop]}) ≡ true
cleanup_{owner} = refl
pub cancel_storage_{owner} : linked_cancel_storage (executable_program.functions {names[ctor]})
    (executable_program.functions {owner}) (executable_program.functions {names[drop]})
cancel_storage_{owner} = (refl, refl)
''')
            output.append(f'''pub sites_{owner} :
    linked_poll (executable_program.functions {owner}) {trace}
sites_{owner} = (refl, (refl, (refl, refl)))
''')
            continue
        output.append(f'''pub sites_{owner} :
    linked_calls (executable_program.functions {owner}) ≡ some {trace}
sites_{owner} = refl
''')
    if routes:
        output.append(routeproof.checks(routes))
        output.append(routeproof.links(routes, rows, events, plans))
        import captures
        output.append(captures.checks(routes, rows, events))
        import channelproof
        channels = channelproof.checks(rows, routes, events, owners, typed)
        if channels or suspended.uses:
            output.append(Path(__file__).with_name("Ports.antt.in").read_text())
            output.append(suspended.checks(events, plans))
            output.append(channels)
    return '\n'.join(output)


def standalone(projections, routes=(), *, bind_frames=False):
    from certify import join_crates
    rows = join_crates([[line.split('\t') for line in path.read_text().splitlines()]
                        for path in projections])
    typed = frame_binding.load(projections) if bind_frames else None
    return Path(__file__).with_name('Linked.antt.in').read_text() + checks(rows, routes, typed=typed)
