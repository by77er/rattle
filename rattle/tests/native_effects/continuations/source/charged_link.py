#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Follow the explicit request counter through a cross-crate handler."""
import argparse
from pathlib import Path
import re
import sys

from receiver import render
from stack import HERE, need

sys.path.insert(0, str(HERE.parent / 'local'))
import link
from storage import quotation


def stage(work, folder):
    stem = folder / 'input'
    provider = render.bodies(render.collect(stem.with_suffix('.rt'), crate='input', stack=True), header='stack')
    groups = render.bodies(render.collect(folder / 'handled.rt', stack=True, dependencies=[stem]), header='stack')
    libraries = [('input', provider)]
    src = link.placement.modules(work, quotation(provider + groups), proof=None)
    proof = '''from Prim.Native.String use String
from Prim.Native.Nat use ℕ
from std.Path use subst⁻¹
from std.List use ◌++◌
from TreeBudget.Codes use roundtrip
from TreeBudget.Receivers use paths
from TreeBudget.StackWitness use checked
from RattleLanguage.Value use Value
use TreeBudget.Auto as A
use TreeBudget.Closure as Close
use TreeBudget.AutoWorld as Memory
use TreeBudget.Counter as Counter
use TreeBudget.ReadProtocol as RP
use TreeBudget.Protocol as Protocol
use TreeBudget.ChargedWorld as Physical
use TreeBudget.Rebase as Rebase
use TreeBudget.ChargedTape as Tape
use TreeBudget.Forced as F
use TreeBudget.Meter as Meter
from RattleMachine.Machine use State, running, Steps, halted, Outcome
from RattleMachine.Thread use at_node
from RattleMachine.World use World
from RattleTrees.Node use ret
from RattleMachine.Machine use Starts
from std.Option use some-injective
from RattleDenotation.Platform use Event as Platform
from RattleMachine.Thread use new_thread
from Prim.Native.Nat use ◌≤◌
from std.Path use ap, sym, ◌∙◌
use TreeBudget.NestedWorld as Y
from RattleLanguage.Target use address_space, little_endian
from RattleLanguage.Layout.Scalars use pointer_layout
from RattleLanguage.Bytes use range, number_bytes
from RattleLanguage.Proofs.Bytes use overwrite_inside
from RattleLanguage.Value use ptr
from native.Bool use leb, ltb
from std.Bool use true
from std.Path use subst
use TreeBudget.Install as I
use TreeBudget.Callback as C
from Prim.Native.Nat use ◌+◌
use TreeBudget.Slots as Slots
from RattleDenotation.Operations use call, Invocation
use TreeBudget.Continuations as L
use TreeBudget.Parse as Q
from RattleLanguage.Value use Callee, Pointer, byte, no_provenance
from RattleMemory.Memory use pointer_into
use TreeBudget.Steps as Step
use TreeBudget.Trace as T
use TreeBudget.World as W
use TreeBudget.CallTree as Z
use TreeBudget.Return as R
use TreeBudget.Execution as E
use TreeBudget.Bindings as B
use TreeBudget.SourceRun as X
from RattleMachine.Machine use MayEnd, returned
''' + link.coverage(groups, libraries)
    proof += link.with_source(src, [HERE / 'charged.rt', HERE / 'counted.rt'],
                              [folder / 'input.rt', folder / 'handled.rt'], libraries, groups).split('pub dispatch :')[0]
    need('pub routes :' in proof, 'missing source proof')
    with (src / 'Lib.antt').open('a') as lib:
        for name in ('Replay', 'CallTree', 'Auto', 'Closure', 'AutoWorld', 'Counter', 'Protocol', 'ReadProtocol', 'Slots', 'NestedWorld', 'ChargedWorld', 'Rebase', 'Space', 'ChargedTape'):
            file = name + '.antt'
            (src / file).write_text((HERE / file).read_text().replace('Rattle.', 'TreeBudget.'))
            lib.write('pub mod ' + name + '\n')
    (src / 'Coverage.antt').write_text(proof + (HERE / 'ChargedThread.antt.in').read_text())
    return src


def reject(work, folder):
    src = work / 'src'
    proof = src / 'Coverage.antt'
    original = proof.read_text()
    entered = 'Counter.write counter used, Counter.publish'
    need(original.count(entered) == 1, 'missing counter update')
    late = original[
        original.index('abbrev expected_at :'):original.index('pub accounting :')]
    controls = []
    for name, replacement in [
            ('late', 'Counter.publish, Counter.write counter used'),
            ('twice', 'Counter.write counter used, Counter.write counter used, Counter.publish'),
            ('lost', 'Counter.publish')]:
        controls.append(late.replace('expected', name).replace(entered, replacement))
        controls.append(f'''pub wrong_{name} : Counter.timeline adapter script ≡ {name} (X.source checked).quantity
unfolding TreeBudget.base.specs.Item.child_id
wrong_{name} = refl
''')
    controls.append('''pub wrong_total : Counter.timeline adapter script ≡ expected 2
unfolding TreeBudget.base.specs.Item.child_id
wrong_total = refl

pub no_dispatch : Counter.timeline 0 script ≡ expected (X.source checked).quantity
unfolding TreeBudget.base.specs.Item.child_id
no_dispatch = refl
''')
    reply = "RP.answer 1 (Q.answer (B.result B.byte) 0 (Q.byte 41))"
    for name, letters in [
            ("late_request", f"{reply}, RP.request 1"),
            ("repeated_entry", f"RP.request 1, RP.request 1, {reply}"),
            ("unanswered", "RP.request 1"),
            ("wrong_scope", f"RP.request 2, {reply}"),
            ("wrong_response", "RP.request 1, RP.answer 1 (Q.answer (B.result B.byte) 0 (Q.byte 42))")]:
        controls.append(f'''pub {name} : observe script ≡ [ {letters} ]
unfolding TreeBudget.base.specs.Item.child_id
{name} = refl
''')
    try:
        proof.write_text(original + '\n' + '\n'.join(controls))
        result = link.placement.verdict(work, src, 'wrong', [folder / 'input.theorem', folder / 'handled.theorem'])
        need(result.returncode and not (work / 'wrong').exists() and result.stdout.count('error:') == 10,
             'expected five counter and five protocol failures\n' + result.stdout)
    finally:
        proof.write_text(original)
    print('PASS rejected five counter and five request/reply mutations')


def kernels(work, folder):
    proof = (work / 'src/Coverage.antt').read_text()
    goals = re.findall(r'^ *pub (\w+) :', proof, re.M)
    need({'routes', 'found', 'calls', 'thread', 'memory', 'machine', 'accounting', 'responses',
          'physical', 'replay', 'scheduled', 'detailed', 'every_update', 'updates_prefix', 'trace_prefix', 'trace_complete', 'outstanding', 'spent', 'matched', 'certify', 'limit', 'budget', 'safety',
          'every_return', 'released', 'unique_start'} <= set(goals),
         'missing charged proof goals')
    caches = [folder / name for name in ('input.contracts.cache', 'input.theorem.cache', 'handled.theorem.cache')]
    link.placement.kernels(work, goals=(), caches=caches, coverage_goals=goals)


def run(work, folder):
    work.mkdir()
    src = stage(work, folder)
    result = link.placement.verdict(work, src, 'checked', [folder / 'input.theorem', folder / 'handled.theorem'])
    need(result.returncode == 0 and link.AUDIT in result.stdout.splitlines()
         and not (work / 'checked.axioms').exists()
         and (work / 'checked.cache/TreeBudget.Coverage.oantt').is_file(), result.stdout)
    need((folder / 'handled').read_bytes() == (work / 'checked').read_bytes(), 'proof changed executable')
    print('PASS charged verdict, unchanged executable')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--mutations', action='store_true')
    parser.add_argument('--kernels', action='store_true')
    args = parser.parse_args()
    run(args.work, args.folder)
    if args.kernels:
        kernels(args.work, args.folder)
    if args.mutations:
        reject(args.work, args.folder)
