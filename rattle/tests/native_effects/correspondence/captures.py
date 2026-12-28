# SPDX-License-Identifier: Apache-2.0
"""Follow the nested example's captures from test to combine and both actions."""
import re

from states import ADDRESS, FRAME, LOAD, STORE, TAG, require

TEST = 'app::test'
OUTER = TEST + '::closure-3::async-block'
INNER = TEST + '::closure-1::async-block'
POLL = '::future::impl-Future::poll'
DROP = '::future::impl-Drop::drop'
CAPTURES = {1: ('slot', 'gate', 'sequence'), 2: ('stop',),
            3: ('slot', 'sequence', 'stop'), 4: ('count',)}
REF = r'Place \{ pointer: Copy\((\d+)\), ty: .*, projections: \[\] \}'
DIRECT = re.compile(r'Call\((\d+), Function\(ItemId \{ hash: (\d+) \}, \[.*\]\), \[(.*)\]\)')
CONSTRUCT = re.compile(r'Assign\((\d+), Construct\(Term\((\d+)\), 0, \[(.*)\]\)\)')


def copies(args):
    if not args:
        return []
    require(re.fullmatch(r'Copy\(\d+\)(, Copy\(\d+\))*', args), 'unexpected capture arguments')
    return re.findall(r'Copy\((\d+)\)', args)


def creation(lines, name, functions, types):
    """Evaluate only the straight-line construction prefix, stopping before polling.

    Values are source roles, tuples of roles, and addresses of stack or
    frame slots. Two loans of the same machine type remain distinguishable.
    """
    source = name == TEST
    port = 'sequence' if source else 'gate'
    memory, registers = {}, {}
    if source:
        registers['0'] = 'stop'
    else:
        # The constructor placed its incoming environment into frame field 1.
        env = CAPTURES[3 if name == OUTER else 1]
        pointers = tuple('inherited '+field for field in env)
        memory.update(zip(pointers, env))
        memory[1] = pointers
    terms = lines[0].split('terms: [', 1)[1].split('] }, parameters:', 1)[0]
    terms = re.split(r', (?=\w+\()', terms)
    created = []

    def role(local):
        return memory[registers[local]]

    for line in lines[1:]:
        if line in ('{', 'Label(0)'):
            continue
        if m := re.fullmatch(r'WithStorage\((\d+), .*, \.\.\)', line):
            registers[m[1]] = 'stack'+m[1]
        elif m := re.fullmatch(r'Store\(' + REF + r', Constant\(Int\(U8\), (7|0)\)\)', line):
            memory[registers[m[1]]] = 'slot' if m[2] == '7' else 'count'
        elif m := ADDRESS.fullmatch(line):
            registers[m[1]] = int(m[2])
        elif m := re.fullmatch(r'Assign\((\d+), AddressOf\(' + REF + r'\)\)', line):
            registers[m[1]] = registers[m[2]]
        elif m := LOAD.fullmatch(line):
            registers[m[1]] = role(m[2])
        elif m := STORE.fullmatch(line):
            memory[registers[m[1]]] = registers[m[3]]
            if registers[m[3]] in ('combine', 'gate scope'):
                require(registers[m[1]] == (2 if name == INNER else 4) and
                        registers[m[3]] == ('combine' if name == INNER else 'gate scope'), 'wrong stored child')
                if name == OUTER:
                    require(memory[2] == 'gate channel' and memory[3] == 'gate',
                            'wrong gate storage')
                require(created == ([] if name == INNER else [1, 2]), 'missing inner captures')
                return
        elif m := re.fullmatch(r'Assign\((\d+), Operand\(Copy\((\d+)\)\)\)', line):
            registers[m[1]] = registers[m[2]]
        elif m := re.fullmatch(r'Assign\((\d+), Extract\(Copy\((\d+)\), 0, (\d+)\)\)', line):
            registers[m[1]] = registers[m[2]][int(m[3])]
        elif m := CONSTRUCT.fullmatch(line):
            decl = re.fullmatch(r'Named\(ItemId \{ hash: (\d+) \}, \[.*\]\)', terms[int(m[2])])
            require(decl and decl[1] in types, 'unknown environment type')
            index = types[decl[1]]
            captured = tuple(role(k) for k in copies(m[3]))
            require(captured == CAPTURES[index], f'wrong closure-{index} captures')
            created.append(index)
            registers[m[1]] = 'closure-'+str(index)
        elif m := DIRECT.fullmatch(line):
            call, args = functions[m[2]], copies(m[3])
            operands = tuple(registers[k] for k in args)
            if call == 'resumable::impl-Channel-Q-R::new':
                value = port+' channel'
            elif call == 'resumable::impl-Channel-Q-R::split':
                require(role(args[0]) == port+' channel', 'split wrong channel')
                value = port, port+' handler'
            elif call in (OUTER, INNER):
                require(call == (OUTER if source else INNER) and
                        operands == ('closure-3' if source else 'closure-1',), 'wrong async environment')
                value = 'body'
            elif call == 'resumable::impl-Handler-a-Q-R::handle':
                require(operands == (port+' handler', 'body', 'closure-4' if source else 'closure-2'),
                        'wrong handler environment')
                value = port+' scope'
            elif call == 'resumable::run':
                require(source and operands == ('sequence scope',) and created == [3, 4],
                        'wrong outer scope')
                return
            elif call == 'app::combine':
                require(name == INNER and tuple(role(k) for k in args) == CAPTURES[1],
                        'wrong combine loans')
                value = 'combine'
            else:
                raise ValueError('unexpected call '+call)
            registers[m[1]] = value
        else:
            raise ValueError('unexpected capture instruction '+line)
    raise ValueError('incomplete creation prefix')


def check_captures(text, runtime):
    rows = re.findall(r'^fn (\d+) (\S+) (.*?)(?=^fn |^decl |\Z)', text, re.M | re.S)
    items = {name: body.splitlines() for _, name, body in rows}
    functions = {key: name for key, name, _ in rows}
    functions.update(re.findall(r'^fn\t(\d+)\t(\S+)', runtime, re.M))
    types = {}
    for index, fields in CAPTURES.items():
        name = TEST + f'::closure-{index}'
        match = re.search(r'^decl (\d+) '+name+r' Type\(.*?variants: \[\[(.*?)\]\]', text, re.M)
        expected = ', '.join(f'Term({i})' for i in range(len(fields)))
        require(match and match[2] == expected, f'wrong closure-{index} layout')
        types[match[1]] = index
    for name in TEST, OUTER, INNER:
        creation(items[name if name == TEST else name + POLL], name, functions, types)
    for name in OUTER, INNER:
        wrapper(items, name, functions)
    actions(items)
    return CAPTURES


def wrapper(items, name, functions):
    """A pending wrapper must still address the child and its backing storage."""
    ctor = items[name]
    poll = items[name + POLL]
    drop = items[name + DROP]
    outer = name == OUTER
    fields = [2, 3, 4] if outer else [2]
    require('Constant(Int(U32), 0), Copy(0), Constant(' in ctor[2] and
            ctor[2].count('Constant(Term(') == len(fields), 'wrong wrapper constructor')
    entry = re.search(r'entry: Resume\(' + FRAME + r', \d+, 2\)', poll[0])
    require(entry and entry[1] == '0' and poll[2] == 'Label(0)' and
            [m.groups() for s in poll if (m := TAG.fullmatch(s))] == [('0','1'), ('0','2')],
            'wrong wrapper states')
    child = 'resumable::impl-Future-for-Scope-Q-R-F-H' if outer else 'app::combine::future::impl-Future'
    cleanup = [('resumable::Port::impl-Drop::drop', 3), ('resumable::Channel::impl-Drop::drop', 2)] if outer else []
    dispose = 'resumable::Scope::impl-Drop::drop' if outer else 'app::combine::future::impl-Drop::drop'
    arms = '\n'.join(drop[4:-1]).split('}\n{')
    require('Field(0, 0)' in drop[2] and re.findall(r'keys: \[(\d+)\]', drop[3]) == ['0', '1']
            and len(arms) == 3 and 'Call(' not in arms[0] + arms[2], 'wrong wrapper drop dispatch')
    for lines, expected in [
        (poll[poll.index('Label(1)')+1:],
         [(child+'::poll', fields[-1]), (child+'::finish', fields[-1]), *cleanup]),
        (arms[1].strip('{}\n').splitlines(), [(dispose, fields[-1]), *cleanup]),
    ]:
        restored = [ADDRESS.fullmatch(s) for s in lines[:len(fields)]]
        require(all(restored) and [int(m[2]) for m in restored] == fields, 'wrong restored storage')
        addresses, observed = {}, []
        for line in lines:
            if m := ADDRESS.fullmatch(line):
                addresses[m[1]] = int(m[2])
            elif m := re.fullmatch(r'Assign\((\d+), AddressOf\(' + REF + r'\)\)', line):
                addresses[m[1]] = addresses[m[2]]
            elif m := DIRECT.fullmatch(line):
                observed.append((functions[m[2]], addresses[copies(m[3])[0]]))
        require(observed == expected, 'wrong wrapper child or cleanup order')


def actions(items):
    """The gate reads the captured stop flag. The sequence updates its own count."""
    flag = items[TEST+'::closure-2::FnMut::call_mut']
    count = items[TEST+'::closure-4::FnMut::call_mut']
    field = re.compile(r'Assign\((\d+), Load\(' + FRAME + r'\)\)')
    for body, typ in [(flag, 'Bool'), (count, 'Int(U8)')]:
        src, loaded = field.fullmatch(body[3]), LOAD.fullmatch(body[4])
        require(src and src[2] == '0' and loaded and loaded[2] == src[1] and loaded[3] == typ,
                'wrong callback capture')
        if body is flag:
            require(body[5] == f'Cond(Copy({loaded[1]}), .., ..)', 'wrong stop condition')
        else:
            add = DIRECT.fullmatch(body[5])
            dest, store = field.fullmatch(body[6]), STORE.fullmatch(body[7])
            require(add and add[3] == f'Copy({loaded[1]}), Constant(Int(U8), 1)' and
                    dest and dest[2] == '0' and store and store.groups() == (dest[1], typ, add[1]),
                    'wrong counter write')
