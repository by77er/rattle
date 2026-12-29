#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Verify which of three nested handler closures supplies each parse call."""
import argparse
import json
from hashlib import sha256
import re
from pathlib import Path
import subprocess
import sys
import tempfile

from receiver import examples, render
from stack import ROOT, HERE, LocalProgram, need

sys.path.insert(0, str(HERE.parent / 'local'))
import link


def inputs():
    ms = dict(examples())['Triple']
    provider, original, emitted, _ = [json.loads(line) for line in ms['StackWitness'].splitlines()
                                      if line.strip().startswith('"')]
    need(original.count('Some(29)') == original.count('Some(7)') == 1, 'stale inner literals')
    swapped = re.sub(r'Some\((29|7)\)', lambda m: 'Some(7)' if m[1] == '29' else 'Some(29)', original)
    return provider, emitted, original, swapped


def application(work, provider, stem, source):
    path = work / 'app.rt'
    path.write_text(LocalProgram(source, 'app', [LocalProgram(provider, 'input').summary()]).emit())
    raw = render.collect(path, stack=True, dependencies=[stem])
    return render.bodies(raw, header='stack')


def build(work, stem):
    tool = ROOT / 'build/effects'
    args = ['--threads', '1', '--crate-name', 'app']
    files = [p for dep in (ROOT / 'bazel-bin/library/core/core', stem)
             for p in ('--interface', dep.with_suffix('.rti'), '--codegen-interface', dep.with_suffix('.rtc'),
                       '--contracts', dep.with_suffix('.contracts'))]
    logic = (ROOT / 'compiler/cli/requests/tests/logic.args').read_text().splitlines()
    theorem, binary = work / 'app.theorem', work / 'app'
    subprocess.run([tool, 'theorem', *args, '--library-crates', 'core', *files, *logic, '--untracked',
                    '--antt', 'Lib.antt=effects/proofs/Lib.antt', '--output', theorem, work / 'app.rt'],
                   check=True)
    subprocess.run([tool, 'typing', *args, '--library-crates', 'core', *files, *logic,
                    '--output', work / 'app.typing', theorem], check=True)
    subprocess.run([tool, 'verdict', *args, *link.placement.linux_logic(), '--output', binary,
                    ROOT / 'bazel-bin/library/core/core.theorem', stem.with_suffix('.theorem'), theorem],
                   check=True)
    need(not (work / 'app.axioms').exists(), 'conditional verdict')
    subprocess.run([binary], check=True, timeout=30)


# The numbers are hypotheses. Every identity is recomputed using
# closure_id and method in Shadow.ids, independently of quotation order.
EDGES = {
    'Inner': (3, 1716840769034832770, 15487017680589392502, 15484202930821740017,
              7020045992341387545, 1888093429889223701, 3182033947191368080, 16154112284047650163),
    'Middle': (2, 11087958842116043551, 15484765880775194824, 15481951131007542339,
               415157682857544439, 8570170452441225459, 17022370056046486518, 1549492197795785041),
    'Outer': (1, 8142033555527078732, 15483077030914641178, 15480262281146988693,
              8444837019327567133, 210305414965559801, 347262102031846756, 10294421056709116343)
}


def callback(shared, clause, answer):
    # Recheck the callback proof at the actual function ids and byte.
    text = (HERE / 'Callback.antt').read_text().replace('Rattle.', 'TreeBudget.')
    text = text[:text.index('nonempty :')] + text[text.index('abbrev pub value'):]
    text = text[:text.index('pub record State')] + text[text.index('mod _ (s : State)'):]
    text = 'from TreeBudget.Callback use State, decoded, Memory\n' + text
    text = text.replace('347262102031846756', str(shared)).replace('10294421056709116343', str(clause))
    return re.sub(r'\b41\b', str(answer), text).replace('ok41', 'ok_byte').replace('some41', 'some_byte')


IMPORTS = '''use TreeBudget.ReadPath as ReadPath
use TreeBudget.Preservation as Preserve
use TreeBudget.Protocol as Protocol
use TreeBudget.ReadProtocol as RP
from std.List use ◌++◌
use TreeBudget.Meter as Meter
use TreeBudget.Forced as Paths
use TreeBudget.NestedTape as Tape
use TreeBudget.NestedPick as Pick
use TreeBudget.NestedBound as Bound
from RattleMachine.Statics use initial_memory
from RattleMachine.Thread use new_thread, at_node
from RattleDenotation.Platform use Event as Platform
from RattleMachine.Machine use running, halted, Outcome, State, Starts, start as boot, Steps as Run
from RattleMachine.World use World as FinalState
from std.Option use some-injective
from std.Path use sym, ap
from RattleTrees.Tree use ret
from RattleLanguage.Value use Value
from Prim.Native.Nat use ◌≤◌, ◌+◌
from std.Path use subst
from native.Bool use leb, ltb
from std.Bool use true
from RattleLanguage.Target use address_space, little_endian
from RattleLanguage.Bytes use range, number_bytes
from RattleLanguage.Proofs.Bytes use overwrite_inside
use TreeBudget.Slots as Slots
from Prim.Native.String use String
from TreeBudget.Codes use roundtrip
from std.Path use subst⁻¹, ◌∙◌
from TreeBudget.Receivers use paths
use TreeBudget.TypedSites as Sites
use TreeBudget.TypedHistory as Prediction
from TreeBudget.StackWitness use checked
from RattleLanguage.Value use Pointer, ptr
from RattleDenotation.Denotation use run_function
from RattleMachine.Thread use Computation
from RattleTrees.Tree use pure
from RattleLanguage.Types use instance_of, to_args, no_args
from std.Option use get
use TreeBudget.Bindings as B
use TreeBudget.Install as I
use TreeBudget.Frame as F
use TreeBudget.Callback as C
use TreeBudget.Shadow as N
use TreeBudget.SourceRun as X
use TreeBudget.Order as A
use TreeBudget.Return as R
use TreeBudget.Nesting as Z
use TreeBudget.NestedWorld as Y
use TreeBudget.NestedObservation as V
use TreeBudget.Parse as Q
from RattleMemory.Memory use Block
from native.List use length
use TreeBudget.World as World
use TreeBudget.Execution as E
from RattleMachine.Machine use MayEnd, returned
from RattleDenotation.Operations use call, Invocation
from RattleDenotation.Program use enter
from RattleDenotation.Expressions use offset_by
from RattleLanguage.Layout.Scalars use pointer_layout
from RattleLanguage.MemoryOp use load
from TreeBudget.Steps use Event, Runs, Log, access, finish, push, memory
from TreeBudget.Spans use parser, reader
use TreeBudget.Requests as J
use TreeBudget.Trace as T
use TreeBudget.Walk as W
use TreeBudget.Boundary as D
use TreeBudget.Inner as Inner
use TreeBudget.Middle as Middle
use TreeBudget.Outer as Outer
'''


def stage(work, stem, groups, original, replies):
    from storage import quotation
    provider = render.bodies(render.collect(stem.with_suffix('.rt'), crate='input', stack=True), header='stack')
    libraries = [('input', provider)]
    src = link.placement.modules(work, quotation(provider + groups), proof=None)
    proof = IMPORTS + link.coverage(groups, libraries)
    (work / 'shadow.rt').write_text(original)
    proof += link.with_source(src, [HERE.parent.parent / 'resumable/input.rt', work / 'shadow.rt'],
                              [stem.with_suffix('.rt'), work / 'app.rt'], libraries, groups).split('pub dispatch :')[0]
    need('pub routes :' in proof and 'pub typed_action :' in proof, 'missing source proof')
    template = (HERE / 'Receipt.antt.in').read_text()
    modules = ('Shadow', 'Order', 'Requests', 'Replay', 'CallTree', 'Slots', 'Nesting', 'NestedWorld',
               'Space', 'NestedPick', 'NestedTape', 'NestedBound', 'NestedObservation', 'Protocol', 'ReadProtocol',
               'Preservation')
    with (src / 'Lib.antt').open('a') as lib:
        for module in modules:
            file = module + '.antt'
            (src / file).write_text((HERE / file).read_text().replace('Rattle.', 'TreeBudget.'))
            lib.write('pub mod ' + module + '\n')
        for (name, edge), answer in zip(EDGES.items(), replies, strict=True):
            (src / f'{name}.antt').write_text(callback(*edge[-2:], answer))
            lib.write('pub mod ' + name + '\n')
            receipt = template.replace('TAG', name)
            for key, value in zip('DEPTH CALLER ACTION ARM WITNESS ADAPTER SHARED CLAUSE'.split(), edge, strict=True):
                receipt = receipt.replace(key, str(value))
            proof += receipt + (HERE / 'ThreadReceipt.antt.in').read_text().replace('TAG', name).replace('BYTE', str(answer))
    proof += '''
pub responses : N.responses checked ≡
    [ (edge_Inner.depth, Inner.value), (edge_Middle.depth, Middle.value), (edge_Outer.depth, Outer.value) ]
responses = refl

abbrev callbacks : N.Capture linked → N.Capture linked → N.Capture linked → A.Table
callbacks x y z =
    [ (C.callee edge_Outer.adapter, actual_Outer z),
      (C.callee edge_Middle.adapter, actual_Middle y),
      (C.callee edge_Inner.adapter, actual_Inner x) ]

pub itinerary : (x y z : N.Capture linked) →
    A.schedule linked (callbacks x y z) ≡ some
        [ C.callee edge_Inner.adapter, C.callee edge_Middle.adapter, C.callee edge_Outer.adapter ]
unfolding TreeBudget.base.specs.Item.child_id
itinerary x y z = refl

pub trace : (x y z : N.Capture linked) → A.linked checked linked (callbacks x y z)
unfolding TreeBudget.base.specs.Item.child_id
trace x y z = ((returned_Inner x, (returned_Middle y, (returned_Outer z, tt))), refl)

pub quantity : (X.source checked).quantity ≡ 3
quantity = refl
'''
    thread = (HERE / 'NestedThread.antt.in').read_text()
    for name, value in zip(EDGES, replies, strict=True):
        thread = thread.replace(name.upper(), str(value))
    (src / 'Coverage.antt').write_text(proof + thread)
    return src


def accept(work, stem, src, kernels=False):
    result = link.placement.verdict(work, src, 'checked', [stem.with_suffix('.theorem'), work / 'app.theorem'])
    need(result.returncode == 0 and link.AUDIT in result.stdout.splitlines()
         and not (work / 'checked.axioms').exists()
         and (work / 'checked.cache/TreeBudget.Coverage.oantt').is_file(),
         'unverified nested receipts\n' + result.stdout)
    need((work / 'app').read_bytes() == (work / 'checked').read_bytes(), 'proof changed executable')
    if kernels:
        goals = re.findall(r'^ *pub (\w+) :', (src / 'Coverage.antt').read_text(), re.M)
        need(all('receipt_' + name in goals and 'parse_' + name in goals for name in EDGES)
             and {'typed_sites', 'typed_tree', 'typed_history', 'typed_action', 'trace', 'nested_thread', 'physical', 'accounting', 'machine', 'correspondence',
                  'observed_action', 'action_returns', 'detailed', 'prefix_history', 'every_history', 'ordered', 'trace_prefix', 'trace_complete',
                  'prices', 'outstanding', 'layers', 'spent', 'each', 'family', 'preservation',
                  'uniform', 'safety', 'every_return', 'unique_start', 'released', 'budget'} <= set(goals),
             'missing execution claims')
        link.placement.kernels(work, goals=(), coverage_goals=goals, caches=[
            stem.with_suffix('.contracts.cache'), stem.with_suffix('.theorem.cache'), work / 'app.theorem.cache'])


def reject_trace(work, stem, src):
    proof = src / 'Coverage.antt'
    original = proof.read_text()
    negative = 'use TreeBudget.Continuations as Events\n' + original.replace('from TreeBudget.Steps use Event,', 'from TreeBudget.Steps use invoke, reply, Event,')
    proof.write_text(negative + '''
abbrev pending : List Event
pending = [ invoke (J.adapter edge_Inner (Slots.action Slots.regular 6)) ]

pub delayed_charge : cost (only 3) pending ≡ 0
delayed_charge = refl

pub debit_parent : cost (only 2) pending ≡ 1
debit_parent = refl

-- Three requests in total. The first two both hit the innermost
-- adapter, so the aggregate budget cannot detect the substitution.
abbrev redistributed : List Event
redistributed = pending ++ [ reply (J.response 29) ] ++ pending ++ [ reply (J.response 29),
    invoke (J.adapter edge_Outer (Slots.action Slots.regular 0)), reply (J.response 41) ]

pub same_quantity : cost RP.unit redistributed ≡ 3
same_quantity = refl

pub hidden_repeat : cost (only 3) redistributed ≡ 1
hidden_repeat = refl

pub wrong_depth : observe pending ≡ [ RP.request 2 ]
wrong_depth = refl

pub early_reply : observe pending ≡ [ RP.request 3, RP.answer 3 (J.response 29) ]
early_reply = refl

pub wrong_payload : observe (pending ++ [ reply (J.response 7) ]) ≡
    [ RP.request 3, RP.answer 3 (J.response 29) ]
wrong_payload = refl

pub reversed : (x y z : N.Capture linked) →
    A.schedule linked (callbacks x y z) ≡ some
        [ C.callee edge_Middle.adapter, C.callee edge_Inner.adapter, C.callee edge_Outer.adapter ]
unfolding TreeBudget.base.specs.Item.child_id
reversed x y z = refl

pub reordered : (x y z : N.Capture linked) →
    N.refines checked [ actual_Middle y, actual_Inner x, actual_Outer z ]
reordered x y z = ((returned_Middle y, (returned_Inner x, (returned_Outer z, tt))), refl)

pub two_only : (X.source checked).quantity ≡ 2
two_only = refl

abbrev concrete : List Event
concrete = observed Slots.regular (Y.standard linked.declarations.target refl)

-- Keep the completed inner reply but change what the parser returns.
-- A second adapter reply cannot substitute for the u16 result either.
abbrev parser_result : Value → Option ReadPath.Output
parser_result v = ReadPath.observe (V.find adapters)
    [ invoke (J.parser edge_Inner (Slots.action Slots.regular 6)),
      invoke (J.adapter edge_Inner (Slots.action Slots.regular 6)), reply (J.response 29), reply v ]

pub parsed_result : parser_result (J.answer 29) ≡ some (30, (tt, [
    Events.publish X.read, Events.reply X.read 29 ]))
parsed_result = refl

pub changed_transform : parser_result (J.answer 28) ≡ parser_result (J.answer 29)
changed_transform = refl

pub wrong_kind : parser_result (J.response 29) ≡ parser_result (J.answer 29)
wrong_kind = refl

pub missed_dispatch : ReadPath.observe (V.find [ edge_Outer, edge_Inner ]) concrete ≡ some (ReadPath.run checked)
missed_dispatch = refl

pub no_cleanup : length (World.accesses concrete) ≡ 30
no_cleanup = refl

-- Same calls, replies and 33 accesses. The physical addresses differ.
pub wrong_address : World.accesses concrete ≡ Y.operations (λ _. 4096)
wrong_address = refl

pub wrong_parser_answer : Z.checked linked (C.callee edge_Inner.caller)
    (Z.args Slots.regular 6) I.result (J.answer 7)
    (leaf Slots.regular (Y.standard linked.declarations.target refl))
unfolding TreeBudget.base.specs.Item.child_id
wrong_parser_answer = ((refl, refl, refl), (refl, refl, refl))

pub hidden : V.agrees checked [ edge_Outer, edge_Inner ] concrete
hidden = (refl, refl, refl)
''')
    try:
        result = link.placement.verdict(work, src, 'wrong', [stem.with_suffix('.theorem'), work / 'app.theorem'])
        log = result.stdout
        need(result.returncode and not (work / 'wrong').exists() and log.count('error:') == 19
             and all(marker in log for marker in ('cost (only 3) pending ≡ 0',
                                                 'cost (only 2) pending ≡ 1',
                                                 'parser_result (J.answer 28)',
                                                 'parser_result (J.response 29)',
                                                 'ReadPath.observe (V.find',
                                                 'cost (only 3) redistributed ≡ 1',
                                                 'observe pending ≡ RP.request 2 ∷ []',
                                                 'observe pending ≡ RP.request 3 ∷ RP.answer 3',
                                                 'observe (pending ++ reply (J.response 7) ∷ [])',
                                                 'A.schedule linked (callbacks x y z) ≡',
                                                 'actual_Middle y ≡ pure', 'actual_Inner x ≡ pure',
                                                 '(X.source checked).quantity ≡ 2',
                                                 'length (World.accesses concrete) ≡ 30',
                                                 '8192', '4096',
                                                 'J.answer 7', 'reply X.read 7',
                                                 '(3, Q.byte 29) ∷ (1, Q.byte 41)', '{A = ℕ} 2 3')),
             'unexpected source diagnostics\n' + log)
    finally:
        proof.write_text(original)
    print('PASS rejected reordered adapters and continuations, undercharge, incorrect access count and addresses, '
          'wrong parser result, omitted adapter, wrong pending depth, early reply, changed payload, '
          'late charge, charge to parent, duplicate at equal total, dropped parser increment, '
          'byte in place of parser word and missing dispatch')


def reject(work, stem, src):
    # Keep the changed source, quote, theorem and application fixed. Only
    # substitute the two earlier reply claims in the checked proof.
    for role, value in [('Inner', 29), ('Middle', 7)]:
        (src / (role + '.antt')).write_text(callback(*EDGES[role][-2:], value))
    result = link.placement.verdict(work, src, 'stale', [stem.with_suffix('.theorem'), work / 'app.theorem'])
    log = result.stdout
    need(result.returncode and not (work / 'stale').exists()
         and log.count('error:') == 3
         and all(marker in log for marker in ('Inner.clause', 'Middle.clause', 'N.responses checked',
                                             '`29` (expected) and the other has `7` (found)',
                                             '`7` (expected) and the other has `29` (found)')),
         'unexpected stale verdict\n' + log)
    print('PASS rejected both stale linked arm shapes and source replies')


def run(root, stem, kernels, original_kernels=False):
    provider, emitted, original, swapped = inputs()
    need(stem.name == 'input' and stem.with_suffix('.rt').read_bytes() == emitted.encode(),
         'expected the uncharged input fixture')
    for name, text, replies in [('first', original, (29, 7, 41)), ('swapped', swapped, (7, 29, 41))]:
        work = root / name
        work.mkdir()
        groups = application(work, provider, stem, text)
        build(work, stem)
        src = stage(work, stem, groups, text, replies)
        accept(work, stem, src, kernels or (original_kernels and name == 'first'))
        print(f'PASS {name} {replies} theorem, typing, linked thread, source trace, memory, MayEnd, '
              'all paths, full history, ordered prefixes and replies, per-handler budgets, action returns, preservation, release, exit 0', flush=True)
    binary = (root / 'first/app').read_bytes()
    need(binary == (root / 'swapped/app').read_bytes(), 'different optimized binaries')
    print(f'PASS identical executable {len(binary)} bytes SHA-256 {sha256(binary).hexdigest()}', flush=True)
    reject_trace(root / 'first', stem, root / 'first/src')
    reject(root / 'swapped', stem, root / 'swapped/src')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--provider', type=Path, required=True)
    replay = parser.add_mutually_exclusive_group()
    replay.add_argument('--kernels', action='store_true', help='replay both clients with both kernels')
    replay.add_argument('--original-kernels', action='store_true',
                        help='replay only the original with both kernels, check both native verdicts')
    args = parser.parse_args()
    need(Path.cwd() == ROOT, 'run from rattle/')
    with tempfile.TemporaryDirectory() as folder:
        run(Path(folder), args.provider.resolve(), args.kernels, args.original_kernels)
