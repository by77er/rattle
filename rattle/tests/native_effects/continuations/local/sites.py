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

ACTION = re.compile(rb'(rattle_scope_(?:arg\d+|site\d+_ref))\((RattleScopeOp\w+), rattle_scope_(arg|payload)\)')
ACCESS = {'core::ops::Fn::call': 'Shared', 'core::ops::FnMut::call_mut': 'Unique'}


def expected(body, effects):
    for _, _, key in body.calls:
        if key in effects:
            yield tag(key), False
    for scope in body.scopes:
        for key in scope.residual():
            yield tag(key), True
        yield from expected(scope.inside, effects)
        for arm in scope.exits.values():
            yield from expected(arm.plan, effects)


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
    targets = Counter((fn, key, relay) for fn, item in request.functions.items()
                      for key, relay in expected(item.plan, request.effects))
    seen = Counter()
    result = []
    for rows in render.bodies(text, header='stack'):
        owner = rows['stack'][0][0]
        for point, row in enumerate(rows['stmt']):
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
            seen[name, key, relay] += 1
            if not relay:
                check(rows['var'][site.payload][-1] == '"rattle_scope_payload"', 'wrong payload local')
            if owners[owner] == request.crate+'::'+name:
                place = rows['place'][site.receiver_place]
                check(place[1] == 'deref', 'action missing dereference')
                root = rows['place'][nat(place[2])]
                check(root[1] == 'variable' and rows['var'][nat(root[2])][-1] == f'"{receiver}"',
                      'mismatched action argument')
            result.append(dict(owner=owner, operation=key, **asdict(site)))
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
            if name == 'review':
                mutations(program, text, ir, sites[0])
        check(count == 17, 'changed test inventory')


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
