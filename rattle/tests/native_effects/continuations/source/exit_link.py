#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check the exit chosen by a linked local reader and the corresponding machine history."""
import argparse
from hashlib import sha256
from pathlib import Path
import re
import subprocess
import sys

from exits import fixtures, generate, EXPECTED
from stack import HERE, ROOT, LocalProgram, need

sys.path.insert(0, str(HERE.parent / 'local'))
import link
from storage import quotation


def build(work, name, provider, original):
    work.mkdir()
    args = ['--threads', '1', '--library-crates', 'core']
    logic = (ROOT / 'compiler/cli/requests/tests/logic.args').read_text().splitlines()
    contracts, theorems = [], []

    def load(base):
        args.extend(['--interface', base.with_suffix('.rti'), '--codegen-interface', base.with_suffix('.rtc')])
        theorems.append(base.with_suffix('.theorem'))

    core = ROOT / 'bazel-bin/library/core/core'
    load(core)
    contracts.extend(['--contracts', core.with_suffix('.contracts')])
    dep = LocalProgram(provider, 'input')
    app = LocalProgram(original, 'app', [dep.summary()])
    for crate, program in [('input', dep), ('app', app)]:
        base = work / crate
        file = base.with_suffix('.rt')
        file.write_text(program.emit())

        def check(command, *extra):
            subprocess.run(['build/effects', command, '--crate-name', crate, *args, *extra], check=True)

        if crate == 'input':
            check('interface', '--output', base.with_suffix('.rti'), '--codegen-output', base.with_suffix('.rtc'), file)
            check('contracts', *logic, *contracts, '--untracked', '--output', base.with_suffix('.contracts'), file)
            contracts.extend(['--contracts', base.with_suffix('.contracts')])
        check('theorem', *logic, *contracts, '--untracked', '--antt', 'Lib.antt=effects/proofs/Lib.antt',
              '--output', base.with_suffix('.theorem'), file)
        check('typing', *logic, *contracts, '--output', base.with_suffix('.typing'), base.with_suffix('.theorem'))
        if crate == 'input':
            load(base)
        else:
            theorems.append(base.with_suffix('.theorem'))
    binary = work / 'original'
    subprocess.run(['build/effects', 'verdict', '--threads', '1', '--crate-name', 'app',
                    *link.placement.linux_logic(), '--output', binary, *theorems], check=True)
    need(not (work / 'original.axioms').exists(), 'conditional verdict')
    status = subprocess.run([binary], timeout=15).returncode
    need(status == EXPECTED[name][0], 'wrong native status')
    print('PASS', name, 'native exit', status, sha256(binary.read_bytes()).hexdigest())


def stage(work, bundle, provider, original):
    render = link.render
    dep = LocalProgram(provider, 'input')
    app = LocalProgram(original, 'app', [dep.summary()])
    stem = bundle / 'input'
    need(stem.with_suffix('.rt').read_bytes() == dep.emit().encode()
         and (bundle / 'app.rt').read_bytes() == app.emit().encode(), 'emitted source changed')
    library = render.bodies(render.collect(stem.with_suffix('.rt'), crate='input', stack=True), header='stack')
    groups = render.bodies(render.collect(bundle / 'app.rt', stack=True, dependencies=[stem]), header='stack')
    src = link.placement.modules(work, quotation(library + groups), proof=None)
    modules = {'ExitWitness': generate(provider, original),
               'Call': (HERE.parent / 'erasure/poll/Call.antt').read_text(),
               'Continuations': (HERE.parents[1] / 'semantics/src/Continuations.antt').read_text()}
    for folder, names in [
            (HERE, 'Grammar Projection StackSource ExitSource ScopedFold OneShot ExitRun ExitHistory '
             'World Install Callback Return Replay Auto Closure CallTree AutoWorld Parse Choices Legal Limit Rebase NestedWorld ChargedWorld Slots'),
            (HERE.parent / 'local', 'SourceRun Walk Bindings Boundary Publication Reply Trace Steps Execution Forced Recorded Meter')]:
        for name in names.split():
            modules[name] = (folder / (name + '.antt')).read_text()
    with (src / 'Lib.antt').open('a') as lib:
        for name, text in modules.items():
            (src / (name + '.antt')).write_text(text.replace('Rattle.', 'TreeBudget.').replace('direct.', 'TreeBudget.'))
            lib.write('pub mod ' + name + '\n')
    prefix, body = (HERE / 'ExitThread.antt.in').read_text().split('abbrev status :')
    proof = prefix + link.coverage(groups, [('input', library)]) + 'abbrev status :' + body
    imports, body = (HERE / 'ExitSchedule.antt.in').read_text().split('-- Every placement')
    # Main calls the parser through an installation wrapper. The success
    # expression may then invoke a core arithmetic helper. The checker
    # verifies the entire proposed tree against actual linked invocations.
    def call(child, sibling, level):
        indent = ' ' * (8 + level * 2)
        return f"""((refl, refl, refl),
{indent} simp (zero_offset x, zero_offset y, zero_offset z, lo0, hi0, lo1, hi1, lo2, hi2, dec0, dec1) (refl, refl, refl),
{indent}  {child}, {sibling})"""

    tree = 'tt'
    for i in reversed(range(7)):
        extra = 'tt'
        if i == 1 and '.saturating_add(' in original:
            extra = '((refl, refl, refl), (refl, refl, refl), tt, tt)'
        tree = call(tree, extra, i)
    proof = imports + proof + '\n-- Every placement' + body.replace('__CALL_TREE__', tree)
    (src / 'Coverage.antt').write_text(proof)
    return src


def verify(work, bundle, provider, original):
    work.mkdir()
    src = stage(work, bundle, provider, original)
    result = link.placement.verdict(work, src, 'checked', [bundle / 'input.theorem', bundle / 'app.theorem'])
    need(result.returncode == 0 and link.AUDIT in result.stdout.splitlines()
         and not (work / 'checked.axioms').exists()
         and (work / 'checked.cache/TreeBudget.Coverage.oantt').is_file(), result.stdout)
    need((bundle / 'original').read_bytes() == (work / 'checked').read_bytes(), 'proof changed executable')
    print('PASS linked', bundle.name, 'unchanged executable')


def reject(work, bundle):
    src = work / 'src'
    path = src / 'Coverage.antt'
    original = path.read_text()
    tests = {
        'missed': 'decode script ≡ some []',
        'no_adapter': 'O.observe 0 script ≡ some (X.returns checked).1',
        'wrong_status': 'status ≡ int M.u8 (pos 1)',
        'refused': 'decode script ≡ some [ C.publish SourceRun.read, C.canceled SourceRun.read ]',
        'wrong_byte': 'decode script ≡ some [ C.publish SourceRun.read, C.reply SourceRun.read 42 ]',
        'lost_fee': 'Meter.charge price (F.visible (events 4 8 16)) ≡ 0',
        'swapped': ('W.accesses (events 4 8 16) ≡ W.operations 4 16 8 '
                    '(word (pointer_into 0 4)) (word (pointer_into 1 16))'),
        'uncharged': 'C.charge SourceRun.Reply Unit Unit (X.returns checked).1 ≡ 0',
    }
    need(bundle.name == 'Kept', 'mutations are anchored to the retained reply 41')
    try:
        path.write_text(original + ''.join(
            f'\npub {name} : {claim}\nunfolding TreeBudget.base.specs.Item.child_id\n{name} = refl\n'
            for name, claim in tests.items()))
        result = link.placement.verdict(work, src, 'wrong', [bundle / 'input.theorem', bundle / 'app.theorem'])
        need(result.returncode and not (work / 'wrong').exists()
             and result.stdout.count('error:') == len(tests)
             and result.stdout.count('expected type `') == len(tests), result.stdout)
    finally:
        path.write_text(original)
    print('PASS rejected', ', '.join(tests))


def stale(work, bundle, kept):
    """Keep the type-correct bodies and linked program fixed. Change just the scoped claim."""
    need(bundle.name == 'Refused' and kept.name == 'Kept', 'wrong controls')
    need((bundle / 'original').read_bytes() == (kept / 'original').read_bytes(),
         'expected equal executable bytes')
    src = work / 'src'
    witness = src / 'ExitWitness.antt'
    original = witness.read_bytes()
    try:
        witness.write_bytes((kept / 'proof/src/ExitWitness.antt').read_bytes())
        result = link.placement.verdict(work, src, 'stale', [bundle / 'input.theorem', bundle / 'app.theorem'])
        need(result.returncode and not (work / 'stale').exists()
             and result.stdout.count('error:') == 2
             and all(text in result.stdout for text in (
                 'C.reply SourceRun.read 41', 'C.canceled SourceRun.read', 'decode script', 'decode events')), result.stdout)
    finally:
        witness.write_bytes(original)
    print('PASS rejected Kept source paired with Refused machine despite identical executable')


def kernels(work, bundle):
    goals = re.findall(r'^ *pub (\w+) :', (work / 'src/Coverage.antt').read_text(), re.M)
    need({'publication', 'dispatch', 'start', 'found', 'calls', 'thread', 'memory', 'machine',
          'correspondence', 'accounting', 'preserved', 'observed', 'physical', 'matched', 'fee', 'replay',
          'scheduled', 'schedule', 'uniform', 'certified', 'safety', 'released', 'every_return', 'unique_start',
          'all_starts', 'prefix', 'spent'} <= set(goals), 'missing exit claims')
    link.placement.kernels(work, goals=(), coverage_goals=goals, caches=[
        bundle / name for name in ('input.contracts.cache', 'input.theorem.cache', 'app.theorem.cache')],
        extra_goals=['TreeBudget.' + name for name in (
            'ExitWitness.checked', 'ExitRun.checked', 'OneShot.preserves', 'Recorded.run')])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('work', type=Path, help='fresh output directory')
    parser.add_argument('--case', choices=EXPECTED, help='run only this client')
    parser.add_argument('--mutations', action='store_true', help='reject false claims on Kept')
    parser.add_argument('--kernels', action='store_true')
    args = parser.parse_args()
    need(not args.mutations or args.case in (None, 'Kept'), 'mutations require Kept')
    out = args.work.resolve()
    out.mkdir()
    for name, provider, original in fixtures():
        if args.case and name != args.case:
            continue
        bundle = out / name
        work = bundle / 'proof'
        build(bundle, name, provider, original)
        verify(work, bundle, provider, original)
        if args.kernels:
            kernels(work, bundle)
        if args.mutations and name == 'Kept':
            reject(work, bundle)
        if args.mutations and name == 'Refused':
            stale(work, bundle, out / 'Kept')
