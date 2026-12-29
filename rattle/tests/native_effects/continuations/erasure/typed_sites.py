# SPDX-License-Identifier: Apache-2.0
"""Join scoped request operands to typed calls, before type-table erasure.

Only direct, non-elided requests have this shape. Helpers and transparent
forwarders use the separate linked route proofs. The compiler resolves
source type aliases. Compare scalar spelling, and require all types,
including nominal ones, to agree throughout the typed transfer.
"""
import re

from frame_binding import reconstruct


def require(ok, message):
    if not ok:
        raise ValueError('typed request: ' + message)


def runtime(groups):
    methods = {}
    for rows in groups:
        creator, count, _, future, poll, *_ = rows['frame'][0]
        params = [v[-1] for v in rows['var'][:int(count)]]
        if params == ['"self"', '"argument"']:
            name = 'request'
        elif params == ['"self"', '"count"', '"argument"']:
            name = 'request_counted'
        else:
            continue
        table = rows['type']
        receiver = table[int(rows['var'][0][0])]
        require(receiver[:2] == ['reference', 'Unique'], 'invalid runtime receiver')
        heads = [table[int(t)] for t in (receiver[3], future, poll)]
        require(name not in methods and all(h[0] == 'named' for h in heads), 'ambiguous runtime signature')
        methods[name] = (creator, *(h[1] for h in heads))
    require(len(methods) == 2, 'missing runtime signatures')
    return methods


def scalar(source, target):
    expected = {'()':'Unit', 'bool':'Bool', 'char':'Char'}.get(source)
    if re.fullmatch(r'[iu](?:8|16|32|64|128|size)', source):
        expected = 'Int(' + source.capitalize() + ')'
    if expected:
        require(target == ['scalar', expected, '[]'], f'expected {source}, found {target}')


def direct(rows, site, route, operation, methods):
    table, variables, statements = rows['type'], rows['var'], rows['stmt']
    method = 'request_counted' if operation['counter'] else 'request'
    require(route['method'] == method and route['key'] == route['target'], 'wrong operation')
    target, port, future, poll = methods[method]

    # Find marks a lifetime join. It does not write to a variable.
    point = site.point - 1
    while point >= 0 and statements[point][4] == 'find':
        point -= 1
    require(point >= 1, 'missing request constructor')
    write = statements[point][4:]
    call = statements[point-1][4:]
    require(call[0] == 'call' and call[2] == target, 'wrong request constructor')
    require(write[0] == 'write' and write[2:] == ['move', call[1]]
            and rows['place'][int(write[1])][1:] == ['variable', str(site.child)],
            'wrong future transferred to await')
    terms = call[4][1:-1].split(',')[:-1]
    require(len(terms) == 4, 'expected payload, reply and drop witnesses')
    payload, reply = terms[:2]
    scalar(operation['payload'], table[int(payload)])
    scalar(operation['reply'], table[int(reply)])

    def local(index):
        return variables[int(index)][0]

    def nominal(index, head, args):
        row = table[int(index)]
        require(row[:2] == ['named', head] and row[3:] == args, 'inconsistent type arguments')

    require(local(call[1]) == local(site.child), 'wrong request future type')
    nominal(local(site.child), future, terms)
    nominal(local(site.polled), poll, [reply])
    require(local(site.destination) == reply, 'wrong await reply type')
    require(call[5] == 'move', 'missing exclusive receiver')
    receiver = table[int(local(call[6]))]
    require(receiver[:2] == ['reference', 'Unique'], 'nonexclusive port')
    nominal(receiver[3], port, [payload, reply])

    args = call[7:]
    if operation['counter']:
        require(args[0] == 'move', 'missing counter operand')
        count = table[int(local(args[1]))]
        require(count[:2] == ['reference', 'Unique'], 'nonexclusive counter')
        scalar('u8', table[int(count[3])])
        args = args[2:]
    if len(args) == 3 and args[0] == 'constant':
        actual = args[1]
    else:
        require(len(args) == 2 and args[0] in ('move', 'copy'), 'missing payload')
        actual = local(args[1])
    require(actual == payload, 'wrong payload type')

    if len(route['frames']) == 1:
        # Same-signature instances share every generic type argument.
        # Follow the typed reborrow back to the actual formal parameter.
        ports = route['frames'][-1]
        indices = [i for i, (key, _, _) in enumerate(ports) if key == route['key']]
        require(len(indices) == 1 and ports[indices[0]][2] == route['receiver'], 'wrong incoming instance')
        index = int(rows['frame'][0][1]) - len(ports) + indices[0]
        borrows = [s for s in statements[:point-1] if s[4:6] == ['borrow', call[6]]]
        require(len(borrows) == 1 and borrows[0][6] == 'Unique', 'missing unique port borrow')
        place = rows['place'][int(borrows[0][7])]
        require(place[1] == 'deref', 'missing parameter dereference')
        base = rows['place'][int(place[2])]
        require(index >= 0 and base[1:] == ['variable', str(index)]
                and variables[int(base[2])][-1] == '"' + route['receiver'] + '"', 'wrong port parameter')
    return point-1


def check(groups, records, inventory, methods):
    pending = {}
    for route in inventory['routes']:
        if route['elided'] or route['slot'] != 0:
            continue
        span = tuple(route['await_bytes'])
        require(span not in pending, 'duplicate operand span')
        pending[span] = route
    runtime_ids = {method[0] for method in methods.values()}
    for rows in groups:
        calls = {i for i, stmt in enumerate(rows['stmt']) if stmt[4] == 'call' and stmt[6] in runtime_ids}
        plan = reconstruct(records[int(rows['frame'][0][0])])
        for site in plan.sites:
            route = pending.pop(site.span, None)
            if route is not None:
                call = direct(rows, site, route, inventory['operations'][route['key']], methods)
                require(call in calls, 'duplicate typed call')
                calls.remove(call)
        require(not calls, 'typed publication without a source request')
    require(not pending, 'no typed await for source request')
