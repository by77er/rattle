# SPDX-License-Identifier: Apache-2.0
"""Check the compiler's actual action calls against a local source program."""
from collections import Counter
from dataclasses import asdict
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path[:0] = [str(ROOT / 'compiler/cli' / sub) for sub in ('requests', 'scoped')]
sys.path.insert(0, str(HERE.parent / 'erasure/quote'))
import render
from combined import LocalProgram
from frame_plan import stack_transfer, nat, check
from local_transfer import tag
from source_inventory import collect

ACTION = re.compile(rb'(rattle_scope_(?:arg\d+|site\d+_ref))\((RattleScopeOp\w+), rattle_scope_(arg|payload)\)')
ACCESS = {'core::ops::Fn::call': 'Shared', 'core::ops::FnMut::call_mut': 'Unique'}


def expected(program):
    """Reconstruct lexical ownership independently of the generated calls."""
    uses = Counter()
    index = 0

    def visit(fn, body, env):
        nonlocal index
        for site in body['sites']:
            target = site['target'] if site['kind'] == 'call' else 'perform'
            for key in site['keys']:
                uses[fn, target, tag(key), env[key]] += 1
        for scope in body['scopes']:
            keys = [arm['key'] for arm in scope['arms']]
            handled = {arm['key'] for arm in scope['arms'] if not arm['forward']}
            inner = {}
            for key in keys + [k for k in scope['inside']['row'] if k not in keys]:
                index += 1
                inner[key] = f'rattle_scope_site{index}_ref'
                if key not in handled:
                    uses[fn, 'relay', tag(key), env[key]] += 1
            visit(fn, scope['inside'], inner)
            for name in ('return', 'cancel'):
                if name in scope['exits']:
                    visit(fn, scope['exits'][name]['plan'], env)

    for fn, data in collect(program, {})['functions'].items():
        plan = data['plan']
        visit(fn, plan, {k: f'rattle_scope_arg{i}' for i, k in enumerate(plan['row'])})
    return uses


def receiver_path(groups, owner, place):
    """Follow self fields through unique constructors to the installed action."""
    path = []
    while True:
        rows = groups[owner]
        start = rows['place'][place]
        check(start[1] == 'deref', 'action missing dereference')
        root = rows['place'][nat(start[2])]
        if root[1] == 'variable':
            var = nat(root[2])
            receiver = rows['var'][var][-1].strip('"')
            check(re.fullmatch('rattle_scope_(arg[0-9]+|site[0-9]+_ref)', receiver),
                  'mismatched action argument')
            if receiver.startswith('rattle_scope_arg'):
                check(var < nat(rows['stack'][0][1]), 'expected an action parameter')
            else:
                init, = [s for s in rows['stmt'] if s[4:6] == ['borrow', str(var)]]
                target = rows['place'][nat(init[7])]
                check(init[6] == 'Unique' and target[1] == 'variable'
                      and rows['var'][nat(target[2])][-1] == f'"{receiver[:-4]}"',
                      'mismatched action installation')
            return path, owner, var, receiver
        check(root[1] == 'field', 'expected a closure field')
        field = nat(root[3])
        env = rows['place'][nat(root[2])]
        check(env[1] == 'deref' and rows['place'][nat(env[2])][1:] == ['variable', '0'],
              'receiver is not captured from self')
        head, closure, *_ = rows['type'][nat(env[0])]
        check(head == 'named' and all(edge['closure'] != closure for edge in path),
              'cyclic or non-nominal capture')
        # Resolve by nominal type, never by closure numbering or textual order.
        parent, point, fields = next_constructor(groups, closure)
        check(len(fields) % 2 == 0 and fields[2*field:2*field+1] == ['move'],
              'missing receiver field')
        captured = fields[2*field+1]
        borrows = [(p, s) for p, s in enumerate(groups[parent]['stmt'][:point])
                   if s[4:6] == ['borrow', captured]]
        check(len(borrows) == 1, 'ambiguous captured action')
        borrow, statement = borrows[0]
        path.append(dict(closure=closure, field=field, parent=parent, constructor=point,
                         borrow=borrow, access=statement[6]))
        owner, place = parent, nat(statement[7])


def next_constructor(groups, closure):
    matches = []
    for owner, rows in groups.items():
        for point, row in enumerate(rows['stmt']):
            if row[4] != 'construct':
                continue
            ty = nat(rows['var'][nat(row[5])][0])
            if rows['type'][ty][:2] == ['named', closure]:
                matches.append((owner, point, row[7:]))
    check(len(matches) == 1, 'ambiguous closure constructor')
    return matches[0]


def inventory(program, text, ir):
    code = program.emit().encode()
    actions = {m.span(): m.groups() for m in ACTION.finditer(code)}
    request = program.suspended
    types, methods, owners = {}, {}, {}
    for line in ir.splitlines():
        cols = line.split('\t')
        if cols[0] == 'local_type':
            types[cols[2]] = cols[1]
        if cols[0] == 'op' and cols[1] in ACCESS:
            methods[tuple(cols[2:])] = ACCESS[cols[1]]
        if cols[0] == 'fn':
            owners[cols[1]] = cols[2]
    targets = expected(request)
    helpers = {request.crate + '::' + fn: sorted(item.plan.row)
               for fn, item in request.functions.items() if item.plan.row}
    seen = Counter()
    result = []
    groups = {}
    for rows in render.bodies(text, header='stack'):
        owner = rows['stack'][0][0]
        check(owner not in groups, 'duplicate typed body')
        groups[owner] = rows
    for owner, rows in groups.items():
        for point, row in enumerate(rows['stmt']):
            if row[4] == 'call' and owners.get(row[6]) in helpers:
                callee = owners[row[6]]
                keys = helpers[callee]
                operands = row[-2*len(keys):]
                check(operands[::2] == ['move'] * len(keys), 'missing action operand')
                for key, var in zip(keys, operands[1::2], strict=True):
                    source, = [s for s in rows['stmt'][:point]
                               if s[4:7] == ['borrow', var, 'Unique']]
                    _, _, _, receiver = receiver_path(groups, owner, nat(source[7]))
                    seen[owners[owner].split('::')[1], callee.split('::')[1], tag(key), receiver] += 1
            if row[4] != 'method':
                continue
            span = nat(row[1]), nat(row[1])+nat(row[2])
            if span not in actions:
                continue
            receiver, key, role = [s.decode() for s in actions.pop(span)]
            access = methods[row[7], row[8]]
            relay = role == 'arg'
            site = stack_transfer(rows, point, types[request.crate+'::'+key], access, relay)
            name = owners[owner].split('::')[1]
            seen[name, 'relay' if relay else 'perform', key, receiver] += 1
            if not relay:
                check(rows['var'][site.payload][-1] == '"rattle_scope_payload"', 'wrong payload local')
            path, origin, var, actual = receiver_path(groups, owner, site.receiver_place)
            check(actual == receiver, 'mismatched action argument')
            result.append(dict(owner=owner, operation=key, captures=path, origin=origin,
                               variable=var, **asdict(site)))
    check(not actions and seen == targets, 'incomplete action census')
    return result


def exercise():
    import os
    import tempfile
    import resolution
    sys.path.insert(0, str(HERE.parent))
    import control
    from verify import make_input

    if 'REQUEST_EXTRACTOR' in os.environ:
        resolution.EXTRACTOR = Path(os.environ['REQUEST_EXTRACTOR']).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        _, runtime = make_input(work)
        core = ROOT / 'bazel-bin/library/core/core'
        args = ['--crate-name', 'app', '--library-crates', 'core']
        for dep in (core, runtime):
            args.extend(['--interface', dep.with_suffix('.rti'),
                         '--codegen-interface', dep.with_suffix('.rtc')])
        fixtures = {name: (HERE.parents[1] / 'resumable' / f'{name}.rt').read_text()
                    for name in ('nested', 'instances', 'forward')}
        fixtures.update(review=(HERE.parent / 'mandatory/review.rt').read_text(),
                        million=(HERE / 'million.rt').read_text(),
                        settlement=control.source('channel', 5, False))
        count = 0
        for name, source in fixtures.items():
            program = LocalProgram(source)
            path, out = work / 'app.rt', work / 'app.ir'
            path.write_text(program.emit())
            resolution.extract(ROOT, args, path, out)
            ir = out.read_text()
            text = render.collect(path, stack=True, dependencies=[runtime])
            sites = inventory(program, text, ir)
            print(name, len(sites), 'typed transfers')
            count += len(sites)
            if name == 'instances':
                swap_actions(program, text, ir)
            if name == 'review':
                mutations(program, text, ir, sites[0])
        check(count == 17, 'changed test inventory')


def swap_actions(program, text, ir):
    # collect takes credit.amount, debit.amount and debit.enabled. The
    # first two are representation-identical. Change only the operand order.
    target, = [line.split('\t')[1] for line in ir.splitlines()
               if line.startswith('fn\t') and line.endswith('\tapp::collect')]
    lines = text.splitlines()
    i, = [i for i, row in enumerate(lines) if row.startswith('stmt ')
          and row.split()[5] == 'call' and row.split()[7] == target]
    args = lines[i].split()
    args[-5], args[-3] = args[-3], args[-5]
    lines[i] = ' '.join(args)
    try:
        inventory(program, '\n'.join(lines), ir)
    except ValueError as exc:
        if 'incomplete action census' not in str(exc):
            raise
    else:
        raise ValueError('accepted cross-instance capture')
    print('PASS rejected same-signature operand swap through closure fields')


def mutations(program, text, ir, site):
    # Mutate compiler facts, keeping the source and all other facts fixed.
    lines = text.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith('stack '+site['owner']+' '))
    index = [i for i in range(start, len(lines)) if lines[i].startswith('stmt ')][site['point']]
    for offset, field, value, expected_error in (
            (-3, 6, 'Shared', 'wrong action loan'),
            (-1, 8, '999', 'invalid payload tuple'),
            (1, 6, '0', 'wrong decision operand'),
            (1, 12, '0', 'invalid action ranges'),
            (0, 2, '0', 'incomplete action census')):
        trial = lines.copy()
        parts = trial[index+offset].split()
        parts[field] = value
        trial[index+offset] = ' '.join(parts)
        try:
            inventory(program, '\n'.join(trial), ir)
        except ValueError as exc:
            if expected_error not in str(exc):
                raise
        else:
            raise ValueError(f'accepted mutation {expected_error}')
    print('PASS rejected five mutated action records')


if __name__ == '__main__':
    exercise()
