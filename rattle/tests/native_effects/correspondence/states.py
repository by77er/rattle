# SPDX-License-Identifier: Apache-2.0
"""Inspect combine's concrete frame in the matched MIR of the nested example."""
import re

# Source roles in the independently written coroutine, in constructor order.
FIELDS = ['tag', 'slot', 'gate', 'sequence', 'first', 'admitted', 'child']
# first is address-taken. Before its first assignment only its address is live.
SPILLED = [{1, 2, 3}, {1, 3}, {1, 5}]
TYPES = {1:'NonNull', 2:'NonNull', 3:'NonNull', 5:'Bool'}
FRAME = r'Place \{ pointer: Copy\(0\), ty: Term\(\d+\), projections: \[Field\(0, (\d+)\)\] \}'
ADDRESS = re.compile(r'Assign\((\d+), AddressOf\(' + FRAME + r'\)\)')
LOAD = re.compile(r'Assign\((\d+), Load\(Place \{ pointer: Copy\((\d+)\), ty: (.*), projections: \[\] \}\)\)')
STORE = re.compile(r'Store\(Place \{ pointer: Copy\((\d+)\), ty: (.*), projections: \[\] \}, Copy\((\d+)\)\)')
TAG = re.compile(r'Store\(' + FRAME + r', Constant\(Int\(U32\), (\d+)\)\)')
CALL = re.compile(r'Call\((\d+), Function\(ItemId \{ hash: (\d+) \}, (\[.*\])\), \[Copy\((\d+)\)(?:, Copy\(1\))?\]\)')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def transfers(lines, writing):
    """Match each temporary frame address to its next typed store or load."""
    addresses, moves = {}, {}
    for line in lines:
        if m := ADDRESS.fullmatch(line):
            pointer, field = m.groups()
            addresses[pointer] = int(field)
        elif m := (STORE if writing else LOAD).fullmatch(line):
            if writing:
                pointer, typ, local = m.groups()
            else:
                local, pointer, typ = m.groups()
            field = addresses.pop(pointer, None)
            require(field in TYPES and TYPES[field] == typ and field not in moves,
                    'unexpected spill field or type')
            moves[field] = local
        else:
            raise ValueError('unexpected transfer ' + line)
    return moves, {v:k for k,v in addresses.items()}


def check(text, runtime):
    items = {name: body.splitlines() for name, body in re.findall(
        r'^fn \d+ (\S+) (.*?)(?=^fn |^decl |\Z)', text, re.M | re.S)}
    base = 'app::combine::future::'
    constructor = items['app::combine']
    poll = items[base + 'impl-Future::poll']
    drop = items[base + 'impl-Drop::drop']
    require('Constant(Int(U32), 0), Copy(0), Copy(1), Copy(2)' in constructor[2],
            'wrong initial state or parameter order')
    entry = re.search(r'entry: Resume\(' + FRAME + r', \d+, 4\)', poll[0])
    require(entry and entry[1] == '0', 'wrong resume field')
    require('parameter_count: 0' in poll[0], 'generic poll')
    table = poll[0].split('terms: [', 1)[1].split('] }, parameters:', 1)[0]
    terms = re.split(r', (?=\w+\()', table)
    require([s for s in poll if s.startswith('Label(')] == [f'Label({n})' for n in range(4)],
            'wrong resume labels')
    require([m.groups() for s in poll if (m := TAG.fullmatch(s))] ==
            [('0', str(n)) for n in range(1, 5)], 'wrong next state')
    initial, _ = transfers(poll[3:9], False)
    require(set(initial) == {1, 2, 3}, 'initial frame')
    require('Field(0, 0)' in drop[2] and re.findall(r'keys: \[(\d+)\]', drop[3]) == list('0123'),
            'drop dispatch')
    arms = '\n'.join(drop[4:-1]).split('}\n{')
    require(len(arms) == 5 and 'Call(' not in arms[0] + arms[-1], 'inactive drop')
    names = {line.split()[2]:line.split()[1] for line in runtime.splitlines() if line.split()[:1] == ['fn']}
    child = 'resumable::impl-Port-Q-R::request::future::'
    report = []
    for n, live in enumerate(SPILLED, 1):
        label = poll.index(f'Label({n})')
        require(poll[label-2] == 'Cond(Constant(Bool, 0), .., ..)', 'reentered initialization')
        end = poll.index('}', label)
        restore, resident = transfers(poll[label+1:end], False)
        require(set(restore) == live and set(resident) == {4, 6}, 'incorrect live fields')
        require(all(restore[i] == initial[i] for i in live if i != 5), 'lost loan')
        call = CALL.fullmatch(poll[end+3])
        require(call and call[2] == names[child+'impl-Future::poll'] and
                call[4] == resident[6], 'polling wrong child')
        # Port::request has payload, reply, and the two Drop witnesses.
        known = [terms[int(i)] for i in re.findall(r'Known\((\d+)\)', call[3])]
        reply = 'bool' if n == 2 else 'u8'
        require(len(known) == 4 and known[0] == 'Type(Int(U8))' and
                known[1] == ('Type(Bool)' if reply == 'bool' else 'Type(Int(U8))'),
                'wrong concrete request type')
        require('VariantOf(Copy('+call[1]+'))' in poll[end+4] and
                'keys: [0]' in poll[end+5], 'wrong pending branch')
        saved, extra = transfers(poll[end+7:next(i for i in range(end+7, len(poll))
                                                if TAG.fullmatch(poll[i]))], True)
        require(saved == restore and not extra, 'saved local differs from resumed local')
        ready = poll.index('}', end+7)
        require(', 0, []))' in poll[ready-2] and poll[ready-1].startswith('Return('), 'missing pending')
        response = re.fullmatch(r'Assign\((\d+), Extract\(Copy\((\d+)\), 1, 0\)\)', poll[ready+3])
        require(response and response[2] == call[1], 'wrong reply')
        finish = CALL.fullmatch(poll[ready+4])
        require(finish and finish[2] == names[child+'impl-Future::finish'] and
                finish.groups()[2:] == call.groups()[2:], 'finishing wrong child')
        if n == 2:
            admitted = response[1]
        else:
            target = resident[4] if n == 1 else initial[1]
            store = STORE.fullmatch(poll[ready+5])
            require(store and store.groups() == (target, 'Int(U8)', response[1]), 'wrong byte destination')
        if n == 3:
            require(restore[5] == admitted and f'Cond(Copy({admitted}), .., ..)' in poll[ready:],
                    'lost admission flag')
        lines = arms[n].strip('{}\n').splitlines()
        require(transfers(lines[:-3], False) == (restore, resident), 'drop restores wrong fields')
        ptr = re.fullmatch(r'Assign\((\d+), AddressOf\(Place \{ pointer: Copy\((\d+)\), .*', lines[-3])
        dispose = CALL.fullmatch(lines[-2])
        require(ptr and ptr[2] == resident[6] and dispose and dispose[4] == ptr[1] and
                dispose[2] == names[child+'impl-Drop::drop'] and dispose[3] == call[3],
                'drop selects wrong child')
        report.append(dict(tag=n, reply=reply,
                           saved=[FIELDS[i] for i in sorted(saved)],
                           resident=['child'] if n == 1 else ['first', 'child']))
    require(', 1, [Copy(' in poll[-3] and poll[-2].startswith('Return('), 'missing ready')
    return report
