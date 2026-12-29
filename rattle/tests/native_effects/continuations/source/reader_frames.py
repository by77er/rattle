# SPDX-License-Identifier: Apache-2.0
"""Propose the open caller trace and physical memory witnesses for each lexical depth."""

IMPORTS = '''from Prim.Native.Nat use ◌+◌
from RattleLanguage.Bytes use range, number_bytes
from RattleLanguage.Target use address_space, little_endian
from RattleLanguage.Proofs.Bytes use overwrite_inside
from RattleMemory.Result use done
from RattleLanguage.Value use Value
from RattleMachine.World use World as State
from native.Bool use leb, ltb
from native.List use get_or, length
from std.Path use ap, subst, ◌∙◌
from TreeBudget.Steps use Event
use TreeBudget.Execution as E
use TreeBudget.NestedWorld as Y
use TreeBudget.Nesting as Z
use TreeBudget.CallTree as Tree
use TreeBudget.World as World
use TreeBudget.Slots as Slots
use TreeBudget.Parse as Q
use TreeBudget.ReadFrames as Frames
'''

MODULES = ('Slots', 'Replay', 'CallTree', 'NestedWorld', 'Nesting', 'ReadFrames')


def product(parts):
    result = 'tt'
    for part in reversed(parts):
        result = f'({part}, {result})'
    return result


def slot(i):
    return 'ok' + '.1' * (i // 3) + '.0.' + ('arm', 'action', 'wrapper')[i % 3]


def physical(n):
    # All installations are live when the innermost wrapper runs.
    # Each read then restores the preceding scope and closes one frame.
    parts = []

    def step(witness, equation):
        parts.append(f'({witness}, at {len(parts) + 1}, {equation},')

    def allocate(i):
        ok = slot(i)
        keys = ['positive', 'aligned', 'small'] + (['free'] if i else [])
        terms = ', '.join(f'{ok}.{key}' for key in keys)
        step(f'p {i}', f'rw ({terms}) refl')

    def store(i):
        if i % 3 == 0:
            step('tt', f'rw ({slot(i)}.aligned, Y.empty (p {i})) refl')
        else:
            step('tt', f'rw ({slot(i)}.aligned, Y.inside (p {i}) 8, Y.full (p {i})) refl')

    for i in range(0, 3 * n, 3):
        allocate(i)
        allocate(i + 1)
        store(i)
        store(i + 1)
        allocate(i + 2)
        store(i + 2)
    for i in reversed(range(0, 3 * n, 3)):
        for j in (i + 2, i + 1):
            step('tt', f'rw ({slot(j)}.aligned, Y.inside (p {j}) 8, Y.full (p {j})) '
                 f'(ap (λ bs. done (bs, at {len(parts) + 1})) '
                 f'(Y.load_back (Z.address p {j}) (Z.address p {j - 1})))')
        for j in (i + 2, i + 1):
            step('tt', f'rw (Y.inside (p {j}) 8, Y.full (p {j})) refl')
        step('tt', f'rw (Y.inside (p {i}) 0, Y.empty (p {i})) refl')
    return '\n      '.join(parts) + ' refl' + ')' * len(parts)


def addresses(i):
    proof = f'''
  abbrev lo{i} : leb 1 (p {i}) ≡ true
  lo{i} = grind_qf only {slot(i)}.positive
  abbrev hi{i} : ltb (p {i}) (address_space linked.declarations.target) ≡ true
  hi{i} = grind_qf only {slot(i)}.small
'''
    if i % 3 == 1:
        proof += f'''
  abbrev dec{i} : (pointer_layout linked.declarations.target 1).decode
      (Slots.bytes (Slots.address p {i})) ≡ some (ptr (Slots.address p {i}))
  dec{i} =
      let q = Slots.address p {i} in
      let b = number_bytes little_endian 8 q.address q.provenance in
      let a = Z.addr _ _ _ _ {i} _ {slot(i)} in
      subst (λ bs. (pointer_layout linked.declarations.target 1).decode bs ≡ some (ptr q))
        (Y.zero_offset (Slots.bytes q)) (C.decoded linked.declarations.target q _ a.positive a.small
          (overwrite_inside (range 0 8) b I.padding))
'''
    return proof


def frame(d, value, inner):
    i = 3 * (d - 1)
    caller = f'linked (C.callee edge_Site{d}.caller) (Z.args p {i}) I.result (J.answer {value}) plan{d}'
    terms = [f'zero_offset (p {i+2})', f'lo{i+2}', f'hi{i+2}']
    steps = f'Z.parse p {i} edge_Site{d} {value} (parse_log_Site{d} cap{d})'
    children = f'(parse_Site{d} cap{d}, tt)'
    if inner is not None:
        for j in range(i + 3, i + 6):
            terms.extend([f'lo{j}', f'hi{j}'])
        steps = f'Z.install p {i+3} edge_Site{d+1} {inner} (Z.log plan{d+1}) ({steps})'
        children = f'(child{d+1}, {children})'
    terms.extend([f'dec{i+1}', f'lo{i+1}', f'hi{i+1}'])
    declarations = f'''
  abbrev cap{d} : N.Capture linked
  cap{d} = record {{ base = Slots.action p {i}; target = Slots.address p {i};
      action_ok = Z.addr _ _ _ _ {i+1} _ {slot(i+1)};
      arm_ok = Z.addr _ _ _ _ {i} _ {slot(i)}
    }}
  abbrev plan{d} : List Z.Cue
  plan{d} = {steps}
  pub path{d} : Z.checked {caller}
  unfolding TreeBudget.base.specs.Item.child_id
  path{d} = ((refl, refl, refl), simp ({', '.join(terms)}) (refl, refl, refl))
'''
    expansion = f'''      let child{d} = Z.expand {caller}
            (Z.conclude {caller} path{d}) {children} in'''
    rewrite = f'(bytes_Site{d} cap{d}).0, (bytes_Site{d} cap{d}).1, zero_offset (p {i+1})'
    return declarations, expansion, rewrite


def generate(values, receipts):
    values = [int(v) for v in reversed(values)]
    n = len(values)
    entries = [frame(d + 1, values[d], values[d + 1] if d + 1 < n else None)
               for d in reversed(range(n))]
    declarations, expansion, rewrites = zip(*entries)
    valid = 'record { positive = refl; aligned = refl; small = refl; free = refl }'
    regular = product([f'record {{ arm = {valid}; action = {valid}; wrapper = {valid} }}'] * n)
    retired = product(['refl'] * (3 * n))
    client = 'linked (C.callee 12930405624297993497) [] B.byte status_client client'
    expansion = '\n'.join(expansion)
    return f'''
zero_offset : (n : ℕ) → n + 0 ≡ n
zero_offset n = omega

abbrev status_client : Value
status_client = Q.byte (X.source checked).exit

abbrev receipts : List (Native.Receipt linked)
receipts = {receipts}

pub regular : Frames.legal Slots.regular {n} linked.declarations.target
regular = {regular}

mod _ (p : Slots.Cells) (ok : Frames.legal p {n} linked.declarations.target) where
  abbrev at : ℕ → State
  at = Frames.at p {n}

  unfoldable pub replay : World.replay linked.declarations.target (Frames.operations p {n})
      World.initial (Frames.finish p {n})
  replay =
      {physical(n)}
{''.join(addresses(i) for i in range(3 * n))}
{''.join(declarations)}
  abbrev client : List Z.Cue
  client = Z.install p 0 edge_Site1 {values[0]} (Z.log plan1) []

  pub client_path : Z.checked {client}
  unfolding TreeBudget.base.specs.Item.child_id
  client_path = ((refl, refl, refl), simp (lo0, hi0, lo1, hi1, lo2, hi2) (refl, refl, refl))

  pub client_thread : Tree.thread_for linked client status_client
  client_thread =
{expansion}
      Tree.close_for linked client status_client (Z.conclude {client} client_path) (child1, tt)

  abbrev observed : List Event
  observed = T.one (T.main linked) status_client (Z.log client) []

  pub storage : World.accesses observed ≡ Frames.operations p {n}
  storage = rw ({', '.join(rewrites)}) refl

  pub reached : Frames.run checked linked receipts p observed
  reached =
      let end = Frames.finish p {n} in
      let memory_ok = subst⁻¹ (λ ops. World.replay linked.declarations.target ops World.initial end)
            storage replay in
      (client_thread, storage, memory_ok, refl, refl, refl, {retired}, refl, refl, refl,
        E.execution linked (T.main linked) status_client observed end refl client_thread memory_ok)

pub machine : Frames.family checked linked receipts
machine = (regular, λ p ok. (observed p ok, reached p ok))
'''


def wrong_claims():
    return '''
abbrev standard_trace : List Event
standard_trace = observed Slots.regular regular

pub missed_release : length (World.accesses standard_trace) ≡ 65
missed_release = refl

pub wrong_placement : World.accesses standard_trace ≡ Frames.operations (λ _. 4096) 6
wrong_placement = refl

pub live_inner : (get_or (Frames.finish Slots.regular 6).memory 17 (World.block 0 0)).live ≡ true
live_inner = refl
'''
