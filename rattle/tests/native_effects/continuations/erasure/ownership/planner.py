#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check parked inventories from the elaborator's last move-analysis pass."""
import argparse
from collections import defaultdict
from copy import deepcopy
from itertools import product
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from check import ROOT, project
from quote.render import PRELUDE, bodies, collect, quote, seq


def build(work, std):
    # Only the reader sees this diagnostic copy. No compiler crate or
    # interface in the workspace is replaced.
    source = work / 'elaborate'
    shutil.copytree(ROOT / 'compiler/elaborate/src', source)
    subprocess.run(['patch', '-p1', '-F0', '-i', HERE / 'planner.patch'], cwd=source, check=True)
    bin_dir = ROOT / 'bazel-bin'
    compiler = bin_dir / 'compiler'
    library = bin_dir / 'library'
    bootstrap = os.environ.get('RATTLE_BOOTSTRAP', ROOT / 'build/rattle')
    libraries = 'core,os,access,global,alloc,heap,std'

    def files(directory, ext):
        return [p for p in sorted(directory.rglob('*.' + ext))
                if not p.name.endswith('.crate.' + ext)]
    exports = files(compiler, 'rtg') + files(std or library, 'rtg')
    objects = [p for p in files(compiler, 'rts') + files(library, 'rts') if p.name != 'elaborate.rts']
    for name, main, deps in [
        ('elaborate', source / 'lib.rt', 'backend/abi/ffi/foreign base base/stack base/walk body '
         'limits syntax traits traits/held typeck types'),
        ('probe', HERE.parent / 'quote/src/main.rt', 'base body cli driver pool types'),
    ]:
        args = ['--threads', '1', '--crate-name', name]
        stems = [compiler / dep / Path(dep).name for dep in deps.split()]
        stems += [(std or library / lib) / lib for lib in ('core', 'std')]
        headers = [arg for key, ext in [('--interface', '.rti'), ('--codegen-interface', '.rtc')]
                   for path in stems for arg in (key, path.with_suffix(ext))]
        body = work / (name + '.rtb')
        obj = work / (name + '.rts')
        subprocess.run([bootstrap, 'bodies', *args, *headers, '--library-crates', libraries,
                        '--output', body, main], check=True)
        subprocess.run([bootstrap, 'object', *args, '--output', obj, body,
                        *(p for p in exports if p.stem != name)], check=True)
        objects.append(obj)
    reader = work / 'reader'
    subprocess.run([bootstrap, 'link', '--threads', '1', '--crate-name', 'probe', '--unproved',
                    '--output', reader, '--image', compiler / 'cli/rattle/rattle_image', *objects],
                   check=True)
    return reader


def capture(reader, source, work, stack=False):
    out = work / 'body'
    core = ROOT / 'bazel-bin/library/core/core'
    run = subprocess.run([reader, *(['--stack'] if stack else []), 'mir', '--threads', '1', '--crate-name', 'app',
                          '--library-crates', 'core', '--interface', core.with_suffix('.rti'),
                          '--codegen-interface', core.with_suffix('.rtc'), '--output', out, source],
                         check=True, stdout=subprocess.PIPE, text=True)
    return out.read_text(), run.stdout


def inspect(reader, source, work):
    expected = collect(source)
    result, log = capture(reader, source, work)
    if result != expected:
        raise ValueError('instrumentation changed the typed body')
    batches = defaultdict(list)
    for line in log.splitlines():
        op, *fields = line.split()
        if op == 'body':
            [creator] = fields
            batches[creator].append([])
        elif op == 'pass':
            # Loop convergence and early drop insertion can rerun Flow.
            batches[creator][-1].clear()
        elif op in ('at', 'pick', 'skip', 'map', 'park', 'close'):
            batches[creator][-1].append((op, fields))
        else:
            raise ValueError('unexpected planner record ' + line)
    for rows in bodies(expected):
        creator = rows['frame'][0][0]
        first, *again = batches[creator]
        if any(trace != first for trace in again):
            raise ValueError('inconsistent repeated elaboration')
        yield rows, first


def plans(trace):
    # Flow.release sees even moved-out places. Plan.mark_drops considers
    # every nonempty part, retaining only those with a Drop witness.
    states = [row for op, row in trace if op == 'at' and row[2] != '0']
    answers = [(op, row) for op, row in trace if op in ('pick', 'skip')]
    emitted = [row for op, row in trace if op == 'map']
    chosen = []
    for (pos, part, state), (kind, row) in zip(states, answers, strict=True):
        if row[:2] != [pos, part] or state not in ('1', '2'):
            raise ValueError('plan missed a live release')
        if kind == 'pick':
            if row[3] != str(state == '2').lower():
                raise ValueError('plan changed fullness')
            chosen.append((int(pos), part, row[2], state == '2'))
    typed = []
    for (pos, part, witness, guarded), (p, w, place, ty) in zip(chosen, emitted, strict=True):
        if (part, witness) != (p, w):
            raise ValueError('different plan entry at emission')
        typed.append((pos, place, ty, guarded))
    start = None
    for op, row in trace:
        if op == 'park':
            if start is not None:
                raise ValueError('nested cleanup region')
            start = int(row[0])
        elif op == 'close':
            stop = int(row[0])
            if start is None or start >= stop:
                raise ValueError('bad cancellation extent')
            if any(start < int(fields[0]) < stop for op, fields in trace if op == 'skip'):
                raise ValueError('unwitnessed live release in parked arm')
            yield [(p, w, g) for at, p, w, g in typed if start < at < stop]
            start = None
    if start is not None:
        raise ValueError('unclosed cancellation region')


def items(rows, plan):
    # Use the ordinary type numbering and place renderer. Appending these
    # references after all real statements cannot renumber an existing
    # witness. The synthetic rows are never put into the checked program.
    synthetic = deepcopy(rows)
    statements = synthetic['stmt']
    start = len(statements)
    for p, w, _ in plan:
        statements.append([str(len(statements)+1), '0', '0', '""', 'drop', p, w])
    synthetic['frame'][0][8:] = [str(start), str(len(statements))]
    body = quote(synthetic).split('  on_cancel = ')[1]
    found = re.findall(r'\(S\.drop (\(.+\)) (\d+)\) ', body)
    if len(found) != len(plan):
        raise ValueError('unrecognized quoted plan item')
    return [f'({p}, {w})' for p, w in found]


def arms(rows, trace):
    awaits = [s for s in rows['stmt'] if s[4] == 'await']
    flags = [p for p, in rows['flag']]
    for index, (site, plan) in enumerate(zip(awaits, plans(trace), strict=True)):
        start, stop = map(int, site[10:12])
        drops = [s[5:7] for s in rows['stmt'][start:stop] if s[4] == 'drop']
        if drops != [[p, w] for p, w, _ in plan]:
            raise ValueError('typed cancellation differs from plan')
        if any(guarded and p not in flags for p, _, guarded in plan):
            raise ValueError('missing runtime flag')
        if rows['frame'][0][5] == 'true':
            if plan:
                raise ValueError('unexpected drop plan for linear fixture')
            continue
        entries = items(rows, plan)
        guarded = sum(g for _, _, g in plan)
        if guarded > 5:
            raise ValueError('fixture exceeds exhaustive bit enumeration')
        for variant, values in enumerate(product((False, True), repeat=guarded)):
            choices = iter(values)
            bits, due = [], []
            for (place, _, conditional), entry in zip(plan, entries, strict=True):
                live = next(choices) if conditional else True
                if live:
                    due.append(entry)
                # The elaborator can share a flag across different release
                # sites. A definitely-full release must have its flag set.
                if place in flags and live:
                    x = len(rows['var']) + flags.index(place)
                    bits.append(f'(λ n. eqb n {x})')
                else:
                    bits.append('(λ _. false)')
            yield index, variant, bits, due


def reject_changes(rows, trace, split):
    def reject(label, body, events, reason):
        try:
            list(arms(body, events))
        except ValueError as error:
            if str(error) == reason:
                print('PASS rejected', label)
                return
            raise
        raise ValueError('accepted ' + label)
    events = deepcopy(trace)
    next(row for op, row in events if op == 'at' and row[2] == '2')[2] = '1'
    reject('lost conditionality', rows, events, 'plan changed fullness')
    if split:
        # Both components of the pair reach a single release. Only one
        # remains owned by the parent when the first await is parked.
        events = deepcopy(trace)
        start = next(int(row[0]) for op, row in events if op == 'park')
        stop = next(int(row[0]) for op, row in events if op == 'close')
        full = {row[0] for op, row in events if op == 'at' and row[2] == '1'}
        [moved] = [row for op, row in events if op == 'at' and start < int(row[0]) < stop
                   and row[0] in full and row[2] == '0']
        moved[2] = '1'
        reject('resurrected moved part', rows, events, 'plan missed a live release')
    changed = deepcopy(rows)
    [flag] = changed['flag']
    changed['flag'].remove(flag)
    reject('missing flag', changed, trace, 'missing runtime flag')
    changed = deepcopy(rows)
    site = next(s for s in changed['stmt'] if s[4] == 'await')
    start, stop = map(int, site[10:12])
    first, second, *_ = [s for s in changed['stmt'][start:stop] if s[4] == 'drop']
    first[5:], second[5:] = second[5:], first[5:]
    reject('reordered releases', changed, trace, 'typed cancellation differs from plan')


def route(source, creator, index, variant, bits):
    # These fixtures have one Boolean choice each. Choosing install
    # creates the optional Mark. Choosing skip consumes the Guard.
    partial = source.name == 'partial.rt'
    choice = '[]' if len(bits) == 1 else ('[ true ]' if bool(variant) == partial else '[ false ]')
    name = f'{creator}_{index}_{variant}'
    parked = f'park_{name}'
    agreement = 'tt'
    for _ in bits:
        agreement = '((refl, refl), ' + agreement + ')'
    text = f"""
abbrev {parked} : Option R.Park
{parked} = R.park {index+1} typed_{creator} {choice}
pub history_{name} : R.check lang_{creator} typed_{creator} {parked} {index} bits_{name} due_{name}
history_{name} = (refl, {agreement}, order_{name})
"""
    goals = ['history_' + name]
    if partial and len(bits) > 1:
        # First field goes to the child. The first future is cleared
        # only after completing the first await and before the second.
        text += f"""
pub moved_{name} : R.tracks {parked} (S.field (S.variable 3) 0 2) false ×
    R.tracks {parked} (S.variable 12) {str(index == 0).lower()}
moved_{name} = ((refl, refl), (refl, refl))
"""
        goals.append('moved_' + name)
    if len(bits) > 1:
        # The only flag in these fixtures belongs to extra or g. Keep
        # the place and witness explicit so an emitter change is visible.
        local, witness = (6, 9) if partial else (2, 4)
        actual = f'lang_{creator} typed_{creator} {index} (S.variable {local}) {witness}'
        direct = f'direct_{creator}_{index}'
        bit = str(bool(variant)).lower()
        if not variant:
            text += f"""
pub {direct} : G.result {actual}
{direct} = G.specialize {actual} (refl, refl, refl, refl, refl)
"""
            goals.append(direct)
        text += f"""
pub cancel_{name} : G.selected {actual} {parked} {bit}
cancel_{name} = G.cancel {actual} {parked} {bit} {direct} (refl, refl, (refl, refl))
"""
        goals.append('cancel_' + name)
        # The decision is read from install in exchange and skip in
        # conditional. No flag value is supplied on fresh entry.
        arg = 2 if partial else 1
        decision = str(bool(variant) == partial).lower()
        upstream = f'lang_{creator} typed_{creator} {index} {arg} {decision} {bit}'
        combined = f'{upstream} (S.variable {local}) {witness}'
        text += f"""
pub input_{name} : U.result {upstream}
input_{name} = U.prove {upstream} (refl, refl, refl, refl, refl, λ ctx types. (refl, refl))
pub fresh_{name} : U.fresh {combined} {parked}
fresh_{name} = U.start {combined} {parked} input_{name} {direct} (refl, refl, (refl, refl)) refl
"""
        goals.extend(['input_' + name, 'fresh_' + name])
        for previous in range(index + 1):
            resume = f'resumed_{name}_{previous}'
            args = f'{combined} {previous} {index - previous} {parked}'
            text += f"""
pub {resume} : U.resumed {args}
{resume} = U.resume {args} fresh_{name} (refl, refl, refl, λ ctx types. refl)
"""
            goals.append(resume)
        proof, names = physical(combined, creator, index, name, arg + 1)
        text += proof
        goals.extend(names)
        if partial:
            machine = f'(C.lower_coroutine lang_{creator} typed_{creator})'
            call = f'{combined} {machine} {parked} driver'
            text += f"""
pub drive_{name} : Transfer.enters {call}
drive_{name} = Transfer.launch {call} install_{name} caller first_iteration
"""
            goals.append('drive_' + name)
    return text, goals


def physical(args, creator, index, name, parameters):
    positions = '(refl, refl, ' * parameters + 'tt' + ')' * parameters
    checked = '(refl, refl, refl, refl, refl, λ ctx env. refl)'
    model = f'(C.lower_coroutine lang_{creator} typed_{creator}) park_{name}'
    text = f"""
pub entry_{name} : F.started {args} {model}
entry_{name} = F.start {args} {model} refl fresh_{name} {checked}
pub launched_{name} : F.launched {args} {model}
launched_{name} = F.launch {args} {model} entry_{name} (refl, refl, refl, refl, refl, refl, refl)
pub install_{name} : Install.enters {args} {model}
install_{name} = Install.launch {args} {model} launched_{name} {positions}
pub cancel_at_{name} : F.cancellation {args} {model}
cancel_at_{name} = F.cancel {args} {model} refl fresh_{name} (refl, refl, refl, refl, refl)
pub world_{name} : Park.checked {args} {model}
world_{name} = Park.certify {args} {model} cancel_at_{name} (refl, refl, refl, refl, refl, refl)
"""
    goals = ['entry_' + name, 'launched_' + name, 'install_' + name,
             'cancel_at_' + name, 'world_' + name]
    for i in range(index + 1):
        n = f'{name}_{i}'
        selected = f'{args} {i} {index - i} {model}'
        text += f"""
pub select_{n} : F.resumed {selected}
select_{n} = F.resume {selected} refl resumed_{n} {checked}
"""
        goals.append('select_' + n)
    return text, goals


DRIVE = '6996351594143522028'
RUN = '17206952677255285355'


def callers(reader, work):
    ordinary, _ = capture(reader, HERE / 'partial.rt', work, stack=True)
    groups = list(bodies(ordinary, header='stack'))
    definitions = []
    for name in (DRIVE, RUN):
        [body] = [g for g in groups if g['stack'][0][0] == name]
        definitions.append(quote(body))
    return ''.join(definitions)


def fixture(reader, work, histories=False):
    definitions = ["""from Prim.Native.Nat use ℕ
from std.List use List
from std.Bool use Bool
use Rattle.Order as O
""", PRELUDE]
    goals = []
    if histories:
        definitions.append("""use Rattle.Route as R
use Rattle.Guard as G
use Rattle.Upstream as U
use Rattle.Physical as F
use Rattle.Parked as Park
use Rattle.Install as Install
use Rattle.Transfer as Transfer
use Rattle.Handoff as Handoff
use Rattle.Caller as Caller
use Rattle.Driver as Driver
use Rattle.body.specs.Lowering as L
from std.Option use Option
""")
        definitions.append(callers(reader, work))
        definitions.append(f"""
abbrev driver : Option M.Function
driver = L.lower_function lang_{DRIVE} typed_{DRIVE}
pub caller : Caller.shape driver
caller = (refl, refl, refl)

pub first_shape : Driver.shape driver
first_shape = (refl, refl, refl, refl, refl, refl, refl, refl)

pub first_iteration : Driver.reaches driver
first_iteration = Driver.through driver first_shape
abbrev outer : Option M.Function
outer = L.lower_function lang_{RUN} typed_{RUN}
pub chain : Handoff.exact outer
chain = (refl, refl, refl, refl)
pub handoff : Handoff.linked outer
handoff = Handoff.handoff outer chain
""")
        goals.extend(('caller', 'first_shape', 'first_iteration', 'chain', 'handoff'))
    controls = []
    for source in [HERE / 'partial.rt', HERE.parents[2] / 'correspondence/layout.rt']:
        count = 0
        for rows, trace in inspect(reader, source, work):
            creator = rows['frame'][0][0]
            definitions.append(quote(rows))
            if rows['flag']:
                reject_changes(rows, trace, source.name == "partial.rt")
            for index, variant, bits, due in arms(rows, trace):
                name = f'{creator}_{index}_{variant}'
                definitions.append(f"""
abbrev bits_{name} : List (ℕ → Bool)
bits_{name} = {seq(bits)}
abbrev due_{name} : List O.Item
due_{name} = {seq(due)}
pub order_{name} : O.right lang_{creator} typed_{creator} {index} bits_{name} due_{name}
order_{name} = O.exact lang_{creator} typed_{creator} {index} bits_{name} due_{name} refl refl
""")
                goals.append('order_' + name)
                if histories:
                    proof, names = route(source, creator, index, variant, bits)
                    definitions.append(proof)
                    goals.extend(names)
                if variant and len(due) >= 2:
                    controls.append((name, due))
                count += 1
        if not count:
            raise ValueError(f'no cancellable cases for {source}')
        print(f'{source.name} checked {count} inventories')
    if len(controls) != 3:
        raise ValueError('expected both guarded parent sites and conditional')
    return ''.join(definitions), goals, controls


def guard_mutations(src, cmd, env):
    from flags import mutations
    mutations(src / 'Guard.antt', cmd, env, [
        ('safe (M.call to _ _ ⨾ rest) = cond (eqb x to) false (safe rest)',
         'safe (M.call to _ _ ⨾ rest) = safe rest', 'checked'),
        ('safe (M.assign to _ ⨾ rest) = cond (eqb x to) false (safe rest)',
         'safe (M.assign to _ ⨾ rest) = safe rest', 'checked'),
        ('direct b tail = front code +++', 'direct b tail = M.skip +++', 'specialize'),
        ('cond b invoke M.skip +++ rest)) env',
         'cond true invoke M.skip +++ rest)) env', 'guard'),
        ('(direct b tail) run.0', '(direct false tail) run.0', 'cancel'),
    ])


def upstream_mutations(proof, cmd, env, first, second, guard):
    # Give both sides of every rejected theorem the same changed inputs.
    # The certificate must fail against the actual emitted body.
    code = proof.read_text()
    parent, child = first.split('_')[0], guard.split('_')[0]
    wrong = {
        'lost_install': (parent, '0 2 true false'),
        'extra_install': (parent, '0 2 false true'),
        'wrong_argument': (parent, '0 1 true true'),
        'stale_second': (parent, '1 2 true false'),
        'past_last_site': (parent, '2 2 true true'),
        'lost_take': (child, '0 1 true true'),
    }
    bad = ''
    for name, (creator, values) in wrong.items():
        args = f'lang_{creator} typed_{creator} {values}'
        bad += f"""
pub {name} : U.result {args}
{name} = U.prove {args} (refl, refl, refl, refl, refl, λ ctx types. (refl, refl))
"""
    # Enter at the second label and try to skip an earlier poll again.
    resume = f'lang_{parent} typed_{parent} 1 2 true true (S.variable 6) 9 1 1 park_{second}'
    bad += f"""
pub stale_label : U.resumed {resume}
stale_label = U.resume {resume} fresh_{second} (refl, refl, refl, λ ctx types. refl)
"""
    # A different argument, dispatch state or continuation must also
    # fail on the physical poll, independently of the typed path checks.
    fixture = f'lang_{parent} typed_{parent}'
    root = f'{fixture} 0 2 true true (S.variable 6) 9'
    model = f'(C.lower_coroutine {fixture})'
    raw = f'(U.raw {fixture} 0 2 true true)'
    bad_rows = {
        'unrestored_parameter': f'0 22 {raw}',
        'resume_as_initial': f'1 22 {raw}',
        'skipped_program': '0 2 M.skip',
    }
    for name, row in bad_rows.items():
        bad += f"""
pub {name} : F.requirement {root} {model} {row}
{name} = (refl, refl, refl, refl, refl, λ ctx env. refl)
"""
    bad += f"""
pub non_boolean_capture : F.constructible {fixture} 0 0 true true (S.variable 6) 9 {model}
non_boolean_capture = (refl, refl, refl, refl, refl, refl, refl)
"""
    proof.write_text(code + bad)
    try:
        result = subprocess.run(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    finally:
        proof.write_text(code)
    for name in [*wrong, 'stale_label', *bad_rows, 'non_boolean_capture']:
        if result.returncode != 1 or not any(
                f'{proof.name}:' in line and f'in `{name}`' in line and 'TypeMismatch:' in line
                for line in result.stdout.splitlines()):
            raise ValueError(f'unexpected mutation result for {name}\n' + result.stdout[-1800:])
        print('PASS rejected', name)


def check(work, reader, kernels, histories=False):
    text, goals, controls = fixture(reader, work, histories)
    src = project(work)
    config = work / 'antt-project.json'
    data = json.loads(config.read_text())
    data['mounts']['RattleTrees'] = str(ROOT / 'logic/semantics/trees')
    if histories:
        for name in ('Machine', 'Memory', 'Integers', 'Ieee'):
            data['mounts']['Rattle' + name] = str(ROOT / 'logic/semantics' / name.lower())
    config.write_text(json.dumps(data))
    with (src / 'Lib.antt').open('a') as lib:
        def include(folder, module, source=None):
            lib.write(f'pub mod {module}\n')
            (src / f'{module}.antt').write_text((folder / f'{source or module}.antt').read_text())

        for module in ('Restore', 'Order'):
            include(HERE.parent, module)
        if histories:
            for module in ('Tag', 'Cancel', 'Save'):
                include(HERE.parent, module)
            poll = HERE.parent / 'poll'
            for module in ('Call', 'Poll', 'Eligible', 'Nested', 'Clear', 'Scope', 'Align',
                           'Coverage', 'FrameWorld', 'Cells', 'Replay', 'Geometry', 'Placement'):
                include(poll, module)
            include(poll, 'WorldCycle', 'Physical')
            for module in ('Flags', 'History', 'Route', 'Guard', 'Upstream', 'Physical', 'Parked',
                           'Slice', 'Install', 'Allocate', 'Caller', 'Reach', 'Helpers', 'Driver',
                           'Task', 'Waker', 'First', 'Transfer', 'Handoff'):
                include(HERE, module)
        lib.write('pub mod Planned\n')
    proof = src / 'Planned.antt'
    proof.write_text(text)
    cache = work / 'cache'
    env = dict(os.environ, ANTT_CACHE_DIR=str(cache))
    cmd = [os.environ.get('ANTT', ROOT / 'build/antt'), 'check', '-j', '1', src]
    subprocess.run(cmd, env=env, check=True)
    if kernels:
        core = os.environ.get('ANTT_CORE', ROOT / 'build/cargo/release/antt-core')
        wanted = ['Rattle.Planned.' + key for key in goals]
        if histories:
            wanted.extend('Rattle.Route.' + name for name in ('project', 'decides', 'flag', 'declared'))
            wanted.extend('Rattle.Guard.' + name for name in
                          ('write', 'assign', 'invoke', 'prefix', 'guard', 'specialize', 'cancel'))
            wanted.extend('Rattle.Upstream.' + name for name in (
                'stopped', 'previous', 'through', 'sets', 'established', 'prove',
                'binding', 'carry', 'start', 'resume'))
            wanted.extend('Rattle.Physical.' + name for name in (
                'enter', 'run', 'start', 'resume', 'constructor', 'launch', 'cancel'))
            wanted.extend(('Rattle.Cancel.drop_as', 'Rattle.WorldCycle.decode',
                           'Rattle.WorldCycle.cycle', 'Rattle.Parked.cycle', 'Rattle.Parked.certify'))
            wanted.extend(('Rattle.Placement.resolved', 'Rattle.Placement.address',
                           'Rattle.Geometry.valid', 'Rattle.Slice.project_frame', 'Rattle.Slice.place',
                           'Rattle.Slice.read', 'Rattle.Install.fetch', 'Rattle.Install.ready',
                           'Rattle.Install.initialize', 'Rattle.Install.launch'))
            wanted.extend(('Rattle.Allocate.fresh', 'Rattle.Allocate.allocate', 'Rattle.Caller.pointer',
                           'Rattle.Caller.request', 'Rattle.Caller.transfer', 'Rattle.Transfer.launch',
                           'Rattle.Handoff.handoff', 'Rattle.Allocate.preserves', 'Rattle.Allocate.extend',
                           'Rattle.Reach.bind', 'Rattle.Driver.once', 'Rattle.Driver.twice', 'Rattle.Driver.thrice',
                           'Rattle.Driver.first', 'Rattle.Driver.save', 'Rattle.Driver.prepare', 'Rattle.Driver.through',
                           'Rattle.Waker.noop', 'Rattle.Waker.construct', 'Rattle.Task.prepare',
                           'Rattle.First.enter', 'Rattle.First.apply'))
        output = subprocess.check_output([core, '--kernel', 'both', '--hashes',
                    '--allow-native-ext', 'nat,char,string',
                    *(arg for key in wanted for arg in ('--show', key)), cache], text=True)
        lines = output.splitlines()
        names = [line.split('"')[1] for line in lines if line.startswith('-- content hash of the statement of ')]
        if (names != wanted or not {'kernel: new', 'kernel: proved', 'passed'} <= set(lines)
                or sum(s.endswith('; axioms: none') for s in lines) != len(wanted)):
            raise ValueError('incomplete planned inventory evidence')
        for line in lines:
            if line.startswith(('kernel:', 'checked:', '-- content hash of the statement of ',
                                '-- it rests on ', 'passed')):
                print(line)
    if histories:
        from flags import mutations
        first, second, guard = [name for name, _ in controls]
        upstream_mutations(proof, cmd, env, first, second, guard)
        guard_mutations(src, cmd, env)
        mutations(src / 'Caller.antt', cmd, env, [
            ('allocate_stack layout.size layout.align))) allocated',
             'allocate_stack 0 layout.align))) allocated', 'request'),
            ('store p layout.size layout.align bytes))) (λ _. tail p)',
             'store p 0 layout.align bytes))) (λ _. tail p)', 'transfer'),
        ])
        mutations(src / 'Install.antt', cmd, env, [
            ('store base layout.size layout.align bytes', 'store base 0 layout.align bytes', 'launch'),
            ('next (C.local_of lang c arg) ≡ some (bool choice)',
             'next (C.local_of lang c arg) ≡ some (bool true)', 'launch'),
        ])
        mutations(src / 'Parked.antt', cmd, env, [
            ('next bit ≡ some (bool b) ×', 'next bit ≡ some (bool true) ×', 'cycle'),
            ('Run.run target me reads later', 'Run.run target me 0 later', 'cycle'),
        ])
        # The generated coroutine also writes argument zero to slot
        # three. Change just the ordinary driver's source instruction.
        first_store = next(line for line in text.splitlines() if 'S.write (S.variable 3) (S.move 0)' in line)
        mutations(proof, cmd, env, [
            ('S.binary M.gt (S.copy 1) (S.constant 11 0)',
             'S.binary M.gt (S.copy 1) (S.constant 11 1)', 'first_shape'),
            ('S.call 9 (S.method 1 5828525242193335279 0',
             'S.call 9 (S.method 1 5828525242193335279 1', 'first_shape'),
            ('S.write (S.variable 5) (S.move 7)', 'S.write (S.variable 5) (S.move 6)', 'first_shape'),
            (first_store, first_store.replace('S.move 0', 'S.move 1'), 'caller'),
            ('S.move 13) ∷ (S.copy 1) ∷ (S.move 16)', 'S.move 14) ∷ (S.copy 1) ∷ (S.move 16)', 'chain'),
            (f'park_{first} = R.park 1 typed_{first.split("_")[0]} [ true ]',
             f'park_{first} = R.park 1 typed_{first.split("_")[0]} [ false ]', 'history_' + first),
            (f'park_{second} = R.park 2', f'park_{second} = R.park 1', 'history_' + second),
            (f'park_{guard} = R.park 1 typed_{guard.split("_")[0]} [ false ]',
             f'park_{guard} = R.park 1 typed_{guard.split("_")[0]} [ true ]', 'history_' + guard),
            ('S.take (S.field (S.variable 3) 0 2)', 'S.take (S.field (S.variable 3) 1 2)',
             'moved_' + first),
            (f'R.tracks park_{second} (S.variable 12) false',
             f'R.tracks park_{second} (S.variable 12) true', 'moved_' + second),
            (f'R.tracks park_{first} (S.variable 12) true',
             f'R.tracks park_{first} (S.variable 12) false', 'moved_' + first),
        ])
    for (name, due), mutation in zip(controls, ['reorder', 'duplicate', 'omit'], strict=True):
        altered = {'reorder': due[::-1], 'duplicate': due + due[:1], 'omit': due[:-1]}[mutation]
        key = f'due_{name} = '
        proof.write_text(text.replace(key + seq(due), key + seq(altered)))
        run = subprocess.run(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if run.returncode != 1 or not any(
                'Planned.antt:' in line and f'in `order_{name}`' in line and 'TypeMismatch:' in line
                for line in run.stdout.splitlines()):
            raise ValueError('unexpected mutation result\n' + run.stdout[-3600:])
        print(f'PASS rejected {mutation} in order_{name}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kernels', action='store_true')
    parser.add_argument('--histories', action='store_true', help='derive the flag decisions from typed paths')
    parser.add_argument('--stdlib', type=Path, help='flat bootstrap standard library interfaces and exports')
    options = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        check(work, build(work, options.stdlib), options.kernels, options.histories)
