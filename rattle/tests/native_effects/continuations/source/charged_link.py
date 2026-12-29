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


def client_input(folder):
    # Older bundles store only the emitted files for the default reply.
    path = folder / 'client.rt'
    if not path.exists():
        path = HERE / 'counted.rt'
    text = path.read_bytes()
    match = re.search(rb'=> Some\((0|[1-9][0-9]{0,2})\),', text)
    need(match and int(match[1]) <= 255, 'expected a byte reply')
    expected = (HERE / 'counted.rt').read_bytes().replace(b'=> Some(41),', match[0])
    need(text == expected, 'unsupported charged client')
    return path, int(match[1])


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
use TreeBudget.TypedSites as Sites
use TreeBudget.TypedHistory as Prediction
use TreeBudget.ReadPath as ReadPath
from TreeBudget.StackWitness use checked
from RattleLanguage.Value use Value
use TreeBudget.Auto as A
use TreeBudget.Closure as Close
use TreeBudget.AutoWorld as Memory
use TreeBudget.Counter as Counter
use TreeBudget.ReadProtocol as RP
use TreeBudget.Protocol as Protocol
use TreeBudget.Preservation as Preserve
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
from std.Bool use true, false, Bool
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
use TreeBudget.Execution as E
use TreeBudget.Bindings as B
use TreeBudget.SourceRun as X
from RattleMachine.Machine use MayEnd, returned
''' + link.coverage(groups, libraries)
    proof += link.with_source(src, [HERE / 'charged.rt', client_input(folder)[0]],
                              [folder / 'input.rt', folder / 'handled.rt'], libraries, groups).split('pub dispatch :')[0]
    need('pub routes :' in proof and 'pub typed_action :' in proof, 'missing source proof')
    with (src / 'Lib.antt').open('a') as lib:
        for name in ('Replay', 'CallTree', 'Auto', 'Closure', 'AutoWorld', 'Counter', 'Protocol', 'ReadProtocol', 'Preservation', 'Slots', 'NestedWorld', 'ChargedWorld', 'Rebase', 'Space', 'ChargedTape'):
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
    value = client_input(folder)[1]
    controls.append(late.replace('expected', 'other_branch').replace(
        'cond readback', 'cond false' if value == 41 else 'cond true'))
    controls.append(f'''pub wrong_readback : Counter.timeline adapter script ≡ other_branch (X.source checked).quantity
unfolding TreeBudget.base.specs.Item.child_id
wrong_readback = refl

pub wrong_exit : elim path [ none ↦ ⊥ | some out ↦ out.0 ≡ Q.byte {int(value == 41)} ]
unfolding TreeBudget.base.specs.Item.child_id
wrong_exit = refl
''')
    reply = f"RP.answer 1 (Q.answer (B.result B.byte) 0 (Q.byte {value}))"
    for name, letters in [
            ("late_request", f"{reply}, RP.request 1"),
            ("repeated_entry", f"RP.request 1, RP.request 1, {reply}"),
            ("unanswered", "RP.request 1"),
            ("wrong_scope", f"RP.request 2, {reply}"),
            ("wrong_response", f"RP.request 1, RP.answer 1 (Q.answer (B.result B.byte) 0 (Q.byte {(value + 1) % 256}))")]:
        controls.append(f'''pub {name} : observe script ≡ [ {letters} ]
unfolding TreeBudget.base.specs.Item.child_id
{name} = refl
''')
    # The counter and exit code alone cannot distinguish these claims.
    for name, select, answer, byte in [
            ('missing_adapter', '(λ _. none)', value + 1, value),
            ('wrong_parser', 'select', value, value),
            ('wrong_byte', 'select', value + 1, (value + 1) % 256)]:
        controls.append(f'''pub {name} : ReadPath.observe {select} script ≡
    some ({answer}, (tt, [ L.publish X.read, L.reply X.read {byte} ]))
unfolding TreeBudget.base.specs.Item.child_id
{name} = refl
''')
    try:
        proof.write_text(original + '\n' + '\n'.join(controls))
        result = link.placement.verdict(work, src, 'wrong', [folder / 'input.theorem', folder / 'handled.theorem'])
        need(result.returncode and not (work / 'wrong').exists() and result.stdout.count('error:') == 15,
             'expected fifteen counter, branch, protocol and action failures\n' + result.stdout)
    finally:
        proof.write_text(original)
    print('PASS rejected five counter, two branch, five request/reply and three action mutations')


def stale(work, folder, other):
    """Check the original source and typed quotation against another linked crate."""
    need(client_input(folder)[1] != client_input(other)[1], 'expected different replies')
    need((folder / 'handled').read_bytes() == (other / 'handled').read_bytes(),
         'expected identical executable bytes')
    result = link.placement.verdict(work, work / 'src', 'stale',
                                    [folder / 'input.theorem', other / 'handled.theorem'])
    log = result.stdout
    need(result.returncode and not (work / 'stale').exists() and 'error:' in log
         and 'TreeBudget.' in log and 'expected' in log, 'unexpected stale verdict\n' + log)
    print('PASS rejected stale linked client with identical executable')


def kernels(work, folder):
    proof = (work / 'src/Coverage.antt').read_text()
    goals = re.findall(r'^ *pub (\w+) :', proof, re.M)
    need({'routes', 'typed_sites', 'typed_tree', 'typed_history', 'typed_action', 'found', 'calls', 'thread', 'memory', 'machine', 'accounting', 'responses',
          'physical', 'replay', 'scheduled', 'detailed', 'every_update', 'updates_prefix', 'trace_prefix', 'trace_complete', 'outstanding', 'spent', 'matched', 'certify', 'limit', 'budget', 'safety',
          'every_return', 'released', 'unique_start', 'family', 'preservation', 'action_path', 'all_actions'} <= set(goals),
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
    parser.add_argument('--against', type=Path, help='reject another linked client with identical binary')
    parser.add_argument('--mutations', action='store_true')
    parser.add_argument('--kernels', action='store_true')
    args = parser.parse_args()
    run(args.work, args.folder)
    if args.against:
        stale(args.work, args.folder, args.against)
    if args.kernels:
        kernels(args.work, args.folder)
    if args.mutations:
        reject(args.work, args.folder)
