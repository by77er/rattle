#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Reject damaged resume sites using the linked theorem of nested.rt."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'compiler/cli/requests'))
from tap import HERE, linux_logic

# Recompute every suffix from a damaged first arm. Thus the suffix and
# call-trace equations still hold and cannot mask a weak transition check.
CONTROLS = """
abbrev pub change : (ℕ → ℕ) → (ℕ → ℕ) → (ℕ → ℕ) → Body → Body
change tag field local
    (Statement.cond bit
       (label n ⨾ assign a (address_of (field_of frame zero f))
        ⨾ assign x (load place) ⨾ rest) skip ⨾ more) =
    Statement.cond bit
       (label (tag n) ⨾ assign a (address_of (field_of frame zero (field f)))
        ⨾ assign (local x) (load place) ⨾ rest) skip ⨾ more
change tag field local (s ⨾ b) = s ⨾ change tag field local b
change _ _ _ skip = skip

-- Collapse all positive field addresses on both sides of one await.
-- Each save/restore pair still agrees. The active child and all other
-- live values now alias. The call projection does not expose those fields.
abbrev pub merged_fields : Body → Body
merged_fields skip = skip
merged_fields (assign a (address_of (field_of frame zero (suc _))) ⨾ rest) =
    assign a (address_of (field_of frame zero 1)) ⨾ merged_fields rest
merged_fields (s ⨾ rest) = s ⨾ merged_fields rest

abbrev pub merge_homes : Body → Body
merge_homes (Statement.cond bit (label n ⨾ restored) skip ⨾ poll_step ⨾ discriminant
             ⨾ switch test (arm keys pending (otherwise skip)) ⨾ more) =
    Statement.cond bit (label n ⨾ merged_fields restored) skip ⨾ poll_step ⨾ discriminant
    ⨾ switch test (arm keys (merged_fields pending) (otherwise skip)) ⨾ more
merge_homes (s ⨾ rest) = s ⨾ merge_homes rest
merge_homes skip = skip

-- Keep every home distinct but change both sides of each transfer to
-- the same value local. Pairwise matching alone accepts this edit.
abbrev pub merged_values : Body → Body
merged_values skip = skip
merged_values (assign _ (load p) ⨾ rest) =
    assign 123 (load p) ⨾ merged_values rest
merged_values (store (deref a ty) (copy _) ⨾ rest) =
    store (deref a ty) (copy 123) ⨾ merged_values rest
merged_values (s ⨾ rest) = s ⨾ merged_values rest

abbrev pub merge_locals : Body → Body
merge_locals (Statement.cond bit (label n ⨾ restored) skip ⨾ poll_step ⨾ discriminant
             ⨾ switch test (arm keys pending (otherwise skip)) ⨾ more) =
    Statement.cond bit (label n ⨾ merged_values restored) skip ⨾ poll_step ⨾ discriminant
    ⨾ switch test (arm keys (merged_values pending) (otherwise skip)) ⨾ more
merge_locals (s ⨾ rest) = s ⨾ merge_locals rest
merge_locals skip = skip

abbrev pub recompute : Option Function → (Body → Body) → Type 0
recompute (some f) edit =
    elim f.body [
      assign d value ⨾ switch v arms ⨾ skip ↦
        let start = initial_body arms in
        let revised = resume_entries (label 0 ⨾ edit start) (arm_count arms) in
        checked_poll (assign d value ⨾ switch v revised ⨾ skip) (call_sites (label 0 ⨾ edit start))
      | _ ↦ ⊥
    ]
recompute _ _ = ⊥

abbrev pub same_index : ℕ → ℕ
same_index i = i
"""
COMBINE = '8531378633731166868'
PROOF = '(refl, (refl, (refl, refl)))'


def test(bundle, work):
    module = work/'Lib.antt'
    proof = (bundle/'checked/Lib.antt').read_text()
    assert f'linked_poll (executable_program.functions {COMBINE})' in proof
    cleanup, = re.findall(
        rf'linked_cleanup \(executable_program.functions {COMBINE}\) \(executable_program.functions (\d+)\)', proof)
    # Keep the linked program fixed and corrupt only the independent
    # typed input. The linked poll and suffix equations still hold.
    layout, = [line for line in proof.splitlines() if line.startswith(f'pub binding_{COMBINE} :')]
    for case, pattern, replacement in [
            ('wrong_reply', r'(recovery_at 1 [0-9]+ [0-9]+ )\d+', r'\g<1>9991'),
            ('wrong_storage', r'(resident [0-9]+ )\d+', r'\g<1>9992')]:
        damaged, count = re.subn(pattern, replacement, layout, count=1)
        assert count == 1
        proof += '\n' + damaged.replace('binding_' + COMBINE, case) + f'\n{case} = refl\n'
    entry, = [line for line in proof.splitlines() if line.startswith(f'pub entry_{COMBINE} :')]
    goal, arity = entry.rsplit(' ', 1)
    assert arity == '3'
    proof += '\n' + goal.replace('entry_' + COMBINE, 'wrong_arity') + f' 9993\nwrong_arity = entry_{COMBINE}\n'
    initial, = [line for line in proof.splitlines() if line.startswith(f'pub initial_{COMBINE} :')]
    assert 'spill 2 1' in initial
    changed = initial.replace(f'initial_{COMBINE}', 'wrong_mode').replace('spill 2 1', 'resident 2 1')
    proof += f'\n{changed}\nwrong_mode = refl\n'
    proof += CONTROLS
    for name, edit in [('baseline', 'same_index same_index same_index'),
                       ('bad_tag', 'suc same_index same_index'),
                       ('bad_field', 'same_index suc same_index'),
                       ('bad_local', 'same_index same_index suc')]:
        proof += f"""
pub {name} : recompute (executable_program.functions {COMBINE}) (change {edit})
{name} = {PROOF}
"""
    proof += f"""
pub aliasing : recompute (executable_program.functions {COMBINE}) merge_homes
aliasing = {PROOF}
pub clobber : recompute (executable_program.functions {COMBINE}) merge_locals
clobber = {PROOF}
"""
    proof += """
pub duplicate : valid_labels 4 (1 ∷ 1 ∷ 3 ∷ []) ≡ true
duplicate = refl
pub missing : valid_labels 4 (1 ∷ 2 ∷ []) ≡ true
missing = refl
"""
    proof += """
abbrev pub erase_case : ℕ → Arms → Arms
erase_case _ (otherwise b) = otherwise b
erase_case k (arm (n ∷ []) b rest) =
    cond (eqb k n) rest (arm (n ∷ []) b (erase_case k rest))
erase_case _ other = other

abbrev pub damaged_cleanup : ℕ → Option Function → Option Function → Bool
damaged_cleanup k (some p) (some d) =
    elim d.body [
      assign a value ⨾ switch v arms ⨾ skip ↦
        covers_poll p.body (assign a value ⨾ switch v (erase_case k arms) ⨾ skip)
      | _ ↦ false ]
damaged_cleanup _ _ _ = false
"""
    # Removing the finished tag must preserve the valid dispatch. It has
    # no case of its own. The default arm returns without cleanup.
    for state in (4, 0, 1):
        proof += f"""
pub missing_drop_{state} : damaged_cleanup {state} (executable_program.functions {COMBINE})
    (executable_program.functions {cleanup}) ≡ true
missing_drop_{state} = refl
"""
    module.write_text(proof)
    output = work/'rejected'
    result = subprocess.run(['bash', HERE/'verdict.sh', output, module,
                             '--threads', '1', '--crate-name', 'app', *linux_logic(),
                             'bazel-bin/library/core/core.theorem', bundle/'resumable/resumable.theorem',
                             bundle/'app/app.theorem'], cwd=ROOT, stderr=subprocess.PIPE, text=True)
    errors = result.stderr
    # Standalone verdicts print normalized types without source locations.
    expected = ['9991', '9992', '9993', 'change (λ x. suc x) same_index same_index',
                'change same_index (λ x. suc x) same_index',
                'change same_index same_index (λ x. suc x)',
                'merge_homes', 'merge_locals',
                'valid_labels 4 (1 ∷ 1 ∷ 3 ∷ [])',
                'valid_labels 4 (1 ∷ 2 ∷ [])']
    if (not result.returncode or output.exists() or 'found 13 errors' not in errors or
            errors.count('error: expected type `false ≡ true`') != 3 or
            errors.count('expected type `◌≡◌ {0} {A = Bool} (valid_labels') != 5 or
            any(fragment not in errors for fragment in expected)):
        raise RuntimeError('expected transition proof failures: ' + errors[-3600:])
    print('PASS typed binding rejected changes to the reply local, resident field, constructor arity and storage mode')
    print('PASS linked cleanup rejected missing initial and suspended cancellation arms')
    print('PASS linked poll rejected mismatched tag, home, local, aliased fields or locals and duplicate or missing labels')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        test(Path(sys.argv[1]).resolve(), Path(tmp))
