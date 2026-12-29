# SPDX-License-Identifier: Apache-2.0
"""Generate witnesses for the finite allocation tape and successful retirement."""
from reader_frames import product

IMPORTS = '''from Prim.Native.Nat use zero, suc, ◌≤◌
from std.Logic use inr
from RattleLanguage.Target use Target
from std.Option use some-injective
from std.Path use sym
from RattleMachine.Statics use initial_memory
from RattleMachine.Thread use new_thread
from RattleMachine.Machine use State as Machine, running, Starts, Steps as Run, start as boot
use TreeBudget.Forced as Paths
use TreeBudget.Space as Space
use TreeBudget.ReadSpace as Free
use TreeBudget.ReadLimit as Bounds
use TreeBudget.Choices as Choice
use TreeBudget.Limit as Limit
use TreeBudget.ReadForced as Closed
'''

MODULES = ('Space', 'ReadSpace', 'ReadLimit', 'Preservation', 'ReadForced')


def order(n):
    for j in range(n):
        for slot, offset in enumerate((0, 1, 4)):
            yield 3 * j + slot, 6 * j + offset, '0 1' if slot == 0 else '8 8'


def choose(n):
    lines, picks, addresses, validity = [], [], [], []
    for i, step, size in order(n):
        picks.append(f'Space.pick target refl (Frames.at p {n} {step}) {size} (raw {i}) (p {i})')
        lines.append(f"    let p{i} = Bounds.cells [ {', '.join(addresses)} ] in")
        base = f'target refl (Frames.at p{i} {n} {step}) (raw {i})'
        if i % 3:
            candidate = f"Free.pointer {base} {product(['refl'] * i)} refl"
        else:
            candidate = f'Space.arm {base}'
        lines.append(f'    let a{i} = {candidate} in')
        addresses.append(f'a{i}.0')
        if i % 3 == 2:
            validity.append(f'record {{ arm = a{i-2}.1; action = a{i-1}.1; wrapper = a{i}.1 }}')
    lines[0] = '    let p0 = Bounds.cells [] in'
    lines.append(f"    (Bounds.cells [ {', '.join(addresses)} ], {product(validity)},")
    lines.append(f"        {product([f'a{i}.2' for i in range(3 * n)])})")
    return (' × (\n      '.join(picks) + ' × Unit' + ')' * (len(picks) - 1), '\n'.join(lines))


def script(n):
    events = {step: (i, size) for i, step, size in order(n)}
    parts = []
    count = 0
    entries = ['    let e0 = replay p ok in']
    for k in range(11 * n):
        if k:
            entries.append(f'    let e{k} = e{k-1}.3 in')
        if k not in events:
            parts.append(f'    (tt, e{k}.1, Bounds.after tape {count}, e{k}.2, refl, (λ _ _ eq. inr (refl, eq)),')
            continue
        i, size = events[k]
        spot = f'(Frames.at p {n} {k}) {size}'
        path = '.1' * i + '.0'
        parts.append(f'''    (p {i}, e{k}.1, Bounds.after tape {i+1}, e{k}.2, refl,
     Choice.select linked status_client {spot} (Bounds.after tape {i}) (p {i})
       (Limit.adapt linked status_client {spot} (Bounds.raw tape {i}) (raw {i}) (p {i}) h{path} picks{path}),''')
        count += 1
    return '\n'.join(entries + parts) + f'\n    e{11*n-1}.3' + ')' * (11 * n)


def idle(n):
    def suc(i, end):
        return '(suc ' * i + end + ')' * i
    lines = [f'idle _ {suc(i, "zero")} = refl' for i in range(3 * n)]
    lines.append(f'idle _ {suc(3 * n, "_")} = refl')
    return '\n'.join(lines)


def generate(n):
    picks, selection = choose(n)
    return f'''
abbrev target : Target
target = linked.declarations.target

abbrev start : Machine
start = running [ new_thread (T.main linked) ] World.initial

abbrev pick : Slots.Cells → Slots.Cells → Type 0
pick raw p =
      {picks}

pub chosen : (raw : Slots.Cells) → (p : Slots.Cells) × Frames.legal p {n} target × pick raw p
chosen raw =
{selection}

pub physical : (raw p : Slots.Cells) (ok : Frames.legal p {n} target) →
    pick raw p → (tape : Paths.Tape) → Bounds.maps linked status_client (Bounds.sizes {n}) tape raw →
    Paths.script linked status_client (Frames.operations p {n}) World.initial (Frames.finish p {n}) tape
unfolding replay
physical raw p ok picks tape h =
{script(n)}

idle : (p : Slots.Cells) → Paths.idle (Frames.finish p {n})
{idle(n)}

pub clean : (p : Slots.Cells) → Paths.clean (Frames.finish p {n})
clean p = (idle p, refl)

pub detailed : (raw : Slots.Cells) →
    (k : ℕ) × (p : Slots.Cells) × (ok : Frames.legal p {n} target) ×
    ((tape : Paths.Tape) → Bounds.maps linked status_client (Bounds.sizes {n}) tape raw →
       Paths.full linked status_client k (observed p ok) tape start)
detailed raw =
    let q = chosen raw in
    let p = q.0 in
    let ok = q.1 in
    let thread = client_thread p ok in
    (Paths.span linked status_client thread, p, ok, λ tape h.
       let ran = physical raw p ok q.2 tape h in
       Paths.certify linked status_client thread World.initial (Frames.finish p {n}) refl refl tape
        (subst⁻¹ (λ ops. Paths.script linked status_client ops World.initial (Frames.finish p {n}) tape)
          (storage p ok) ran) (clean p))

pub limit : (k : ℕ) × ((end : Machine) (run : Run linked start end) →
    Paths.active linked status_client run ≤ k)
limit = Bounds.uniform linked status_client start (Bounds.sizes {n}) refl (λ raw.
    let c = detailed raw in
    let log = observed c.1 c.2 in
    (c.0, log, λ tape h. (log, refl, c.3 tape h)))

pub schedules : (tape : Paths.Tape) → Closed.witness checked linked receipts start tape
schedules tape =
    let c = detailed (Bounds.raw tape) in
    (c.0, observed c.1 c.2, (c.1, c.2, reached c.1 c.2),
      c.3 tape (Bounds.same linked status_client (Bounds.sizes {n}) tape))

pub unique_start : (s : Machine) → Starts linked (T.main linked) s → start ≡ s
unique_start s started =
    let init : boot (T.main linked) (initial_memory linked started.0) ≡ some start = refl in
    some-injective start s (sym init ∙ started.1)

pub preservation : (s : Machine) → Starts linked (T.main linked) s →
    Closed.result checked linked receipts s
preservation = Closed.prove checked linked receipts start unique_start schedules limit
'''
