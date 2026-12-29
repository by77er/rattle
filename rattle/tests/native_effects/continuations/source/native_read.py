# SPDX-License-Identifier: Apache-2.0
"""Propose per-layer proofs. NativeRead checks their identities, order, arguments and replies."""
from pathlib import Path

from shadow import callback
import reader_frames
import read_schedules
from receiver import render

HERE = Path(__file__).resolve().parent

IMPORTS = '''from TreeBudget.Call use invoke, reply
from RattleDenotation.Expressions use update
use TreeBudget.Wrapper as Bridge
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
from RattleDenotation.Operations use call, Invocation
from RattleDenotation.Program use enter
from RattleDenotation.Expressions use offset_by
from RattleLanguage.Layout.Scalars use pointer_layout
from RattleLanguage.MemoryOp use load
from TreeBudget.Steps use Runs, Log, access, finish, push, memory
from TreeBudget.Spans use parser, reader
use TreeBudget.Requests as J
use TreeBudget.Trace as T
use TreeBudget.Walk as W
use TreeBudget.Boundary as D
use TreeBudget.NativeRead as Native
'''


def child(parent, name):
    # compiler/base/specs/Item.antt. Rechecked using R.method and
    # R.dictionary against the actual typed destinations for every site.
    for byte in name.encode() + b'\xff':
        parent = ((parent ^ byte) * 0x100_0000_01b3) % (1 << 64)
    return parent


def proposal(depth, total):
    root = child(child(0xcbf2_9ce4_8422_2325, 'app'), 'main')
    arm, action, wrapper = (child(root, f'closure-{i}')
                            for i in (2 * depth - 1, 2 * depth, 3 * total - depth + 1))
    caller = child(child(wrapper, 'FnMut'), 'call_mut')
    witness = child(action, 'FnMut')
    adapter = child(witness, 'call_mut')
    shared = child(child(action, 'Fn'), 'call')
    clause = child(child(arm, 'Fn'), 'call')
    return wrapper, (depth, caller, action, arm, witness, adapter, shared, clause)


def stage(src, units, client, values):
    receipt = (HERE / 'Receipt.antt.in').read_text()
    receipt = receipt[:receipt.index('pub identity_TAG')] + receipt[receipt.index('pub selected_TAG'):]
    thread = (HERE / 'ThreadReceipt.antt.in').read_text()
    wrapper_proof = (HERE / 'WrapperCall.antt.in').read_text()
    proof = ''
    imports = IMPORTS + reader_frames.IMPORTS + read_schedules.IMPORTS
    layers = []
    with (src / 'Lib.antt').open('a') as lib:
        for module in ('Shadow', 'Order', 'Requests', 'Protocol', 'ReadProtocol', 'NativeRead', 'Wrapper', *reader_frames.MODULES,
                       *read_schedules.MODULES):
            file = module + '.antt'
            (src / file).write_text((HERE / file).read_text().replace('Rattle.', 'TreeBudget.'))
            lib.write('pub mod ' + module + '\n')
        for depth, answer in enumerate(reversed(values), 1):
            name = f'Site{depth}'
            wrapper, edge = proposal(depth, len(values))
            (src / f'{name}.antt').write_text(callback(*edge[-2:], int(answer)))
            lib.write('pub mod ' + name + '\n')
            imports += f'use TreeBudget.{name} as {name}\n'
            part = receipt + thread
            for key, value in zip('DEPTH CALLER ACTION ARM WITNESS ADAPTER SHARED CLAUSE'.split(), edge, strict=True):
                part = part.replace(key, str(value))
            proof += part.replace('TAG', name).replace('BYTE', str(int(answer)))
            proof += f'''
abbrev layer_{name} : Native.Layer
layer_{name} = record {{ nominal = ({edge[3]}, {edge[2]}, {wrapper}); edge = edge_{name} }}

pub execution_{name} : Native.Execution linked layer_{name} {depth} {int(answer)}
unfolding TreeBudget.base.specs.Item.child_id valid_{name}
execution_{name} = record {{
    identities = (refl, refl, refl, refl, refl, refl, refl, refl, selected_{name},
                  (refl, refl, refl, refl, refl));
    layout = layout_{name};
    parse = λ slot.
      let h = valid_{name} slot.base slot.target slot.action_ok slot.arm_ok in
      let s = state_{name} slot.base slot.target in
      let d = linked.declarations in
      let own = N.action edge_{name} in
      let field = F.capture d own layout_{name} in
      Native.restore linked edge_{name} {int(answer)} layout_{name} slot h.memory.bytes h.memory.field.offset
        (I.exposed d own field slot.target s.b slot.base refl refl slot.arm_ok) (parse_{name} slot)
  }}

abbrev receipt_for_{name} : Native.Receipt linked
receipt_for_{name} = record {{
    layer = layer_{name}; depth = {depth}; value = {int(answer)}; execution = execution_{name}
  }}
'''
            proof += wrapper_proof.replace('TAG', name)
            layers.append(name)

    def bodies(records):
        return render.seq(f"({key}, S.typed_{key})" for key in (x['stack'][0][0] for x in records))

    def languages(records):
        return render.seq(f"S.lang_{x['stack'][0][0]}" for x in records)

    def lowering(records):
        linked = 'tt'
        for record in reversed(records):
            key = record['stack'][0][0]
            linked = f'(linked_{key}, found_{key}, {linked})'
        return linked

    wrappers = 'tt'
    for name in reversed(layers):
        wrappers = f'(wrapper_{name}, {wrappers})'
    chain = '(refl, refl)'
    for _ in layers[:-1]:
        chain = f'(refl, refl, {chain})'
    proof += f'''
pub native_read : Native.verified checked linked {bodies(units)} {bodies(client)}
    {render.seq('receipt_for_' + name for name in layers)}
unfolding TreeBudget.base.specs.Item.child_id
native_read = (typed_tree, (refl, refl, {chain}, λ _. (refl, refl)))

pub complete_read : Bridge.certified checked linked {bodies(units)} {bodies(client)}
    {languages(units)} {languages(client)} {render.seq('receipt_for_' + name for name in layers)}
complete_read = (({lowering(units)}, {lowering(client)}, native_read), {wrappers})
'''
    proof += reader_frames.generate(values, render.seq('receipt_for_' + name for name in layers))
    proof += f'''
pub guaranteed_read : Frames.certified checked linked {bodies(units)} {bodies(client)}
    {languages(units)} {languages(client)} receipts
guaranteed_read = (complete_read, machine)
'''
    proof += read_schedules.generate(len(values))
    proof += f'''
pub all_read : Closed.complete checked linked {bodies(units)} {bodies(client)}
    {languages(units)} {languages(client)} receipts
all_read = (guaranteed_read, preservation)
'''
    return imports, proof


def wrong_claims():
    # The middle arms both return 41. The call, witness and pointer must
    # still come from the selected receiver.
    return '''
pub other_action : (slot : N.Capture linked) →
    Runs linked (enter linked (J.parser edge_Site3 slot.base)) (J.answer 41) (parse_log_Site4 slot)
other_action = parse_Site3

pub other_capture : (slot : N.Capture linked) →
    Runs linked (enter linked (J.parser edge_Site3 slot.target)) (J.answer 41) (parse_log_Site3 slot)
other_capture = parse_Site3

pub other_witness : N.selected linked
    record { depth = 3; caller = edge_Site3.caller; action = edge_Site3.action;
              arm = edge_Site3.arm; witness = edge_Site4.witness; adapter = edge_Site3.adapter;
              shared = edge_Site3.shared; clause = edge_Site3.clause }
other_witness = selected_Site3
''' + reader_frames.wrong_claims()
