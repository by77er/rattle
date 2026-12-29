#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check concrete coroutine lowering using the compiler's Lang.lang_of."""
import argparse
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from compiler_link import compiler_quote, fixtures
from render import HERE, ROOT, bodies
import stored

sys.path.insert(0, str(HERE.parent))
from storage_link import prepare, storage_command, check_kernels


IMPORTS = '''from Rattle.base.specs.Item use child_id
from Rattle.body.specs.Coroutines use lower_coroutine
from Rattle.body.specs.Erasure use LangItems
from Rattle.typed_link.specs.Lang use lang_of
use Rattle.typed_link.specs.Labels
use Rattle.typed_link.specs.Packing
use Rattle.typed_link.specs.Capture
use Rattle.typed_link.specs.FromStored
use Rattle.typed_link.specs.Locate
from Prim.Native.Nat use ℕ
from Prim.Native.String use String
from RattleDenotation.Platform use SystemCall
from RattleGuarantees.Crates use CrateCode
from RattleGuarantees.Guarantee use Claim
from RattleGuarantees.Verified use Loader, IsVerified
from RattleLanguage.Limits use CompilationConfig
from RattleLanguage.Target use Target
from std.List use List
from std.Option use Option
from std.Path use subst, sym
from Rattle.typed_link.specs.Lowers use coroutine_lowering, coroutine_lowering_with
from RattleLanguage.Options use any
from std.Bool use cond, ◌&&◌
'''


def lookup(entries):
    result = 'none'
    for predicate, entry in entries:
        result = f'(cond ({predicate}) ({entry}) {result})'
    return result


def metadata(rows):
    impls = dict(rows['implements'])
    if set(impls) != {x for kind, x, *_ in rows['type'] if kind == 'impl'}:
        raise ValueError('missing impl header, rebuild the typed quotation reader')
    declarations = {(trait, index): name for trait, index, name in rows['declares']}
    slots = {}
    for impl, trait in impls.items():
        members = stored.listing(sorted({m for owner, m in rows['member'] if owner == impl}))
        for (owner, index), name in declarations.items():
            if trait == owner:
                slots[impl, trait, index] = (stored.listing(stored.text(name)), members)
    if not {(x, i) for x, i, _ in rows['method']} <= {(x, i) for x, _, i in slots}:
        raise ValueError('method outside the declared slots')
    # Reconstruct the finite Known lookups independently of the renderer's
    # method IDs. A default is used when no such member belongs to the impl.
    shows = lookup((f'eqb x {impl}', f'some {trait}') for impl, trait in impls.items())
    method = lookup(
        (f'eqb x {x} && eqb t {t} && eqb i {i}',
         f'let m = child_id x {name} in cond (any (eqb m) {members}) (some m) none')
        for (x, t, i), (name, members) in slots.items())
    return stored.raw(rows, impl_shows='λ x. ' + shows, own_method='λ x t i. ' + method), slots


def checked_body(rows):
    id = rows['frame'][0][0]
    raw, slots = metadata(rows)
    source = raw + f'''
abbrev pub actual_{id} : LangItems
actual_{id} = lang_of known_{id} function_{id}.table

pub metadata_{id} : actual_{id} ≡ record Q.lang_{id} {{ own_method = actual_{id}.own_method }}
unfolding function_{id}
metadata_{id} = refl
'''
    for impl, _, index in slots:
        source += f'''
pub slot_{id}_{impl}_{index} : actual_{id}.own_method {impl} {index} ≡ Q.lang_{id}.own_method {impl} {index}
unfolding function_{id} child_id
slot_{id}_{impl}_{index} = refl
'''
    source += f'''
pub machine_{id} : coroutine_lowering known_{id} raw_{id} ≡ lower_coroutine Q.lang_{id} Q.typed_{id}
unfolding coroutine_lowering_with listing reads visit number shows is_marker term_of node_at body_at place_of raw_{id} function_{id} child_id
machine_{id} = refl

pub labels_{id} : Labels.check actual_{id} (typed_coroutine_with known_{id} raw_{id} [])
unfolding function_{id} child_id
labels_{id} = subst (Labels.check actual_{id}) (sym link_{id}) (refl, refl)

pub arguments_{id} : Capture.check actual_{id} Q.typed_{id} ≡ true
unfolding function_{id} child_id
arguments_{id} = refl

pub packing_{id} : Packing.faithful actual_{id} Q.typed_{id}
    (Packing.states actual_{id} Q.typed_{id})
unfolding function_{id} child_id
packing_{id} = Packing.sound actual_{id} Q.typed_{id} (Packing.states actual_{id} Q.typed_{id}) refl

pub checked_{id} {{κ μ}} : {{target : Target}} {{limits : CompilationConfig}}
    {{system : String → Option SystemCall}} {{Input : Type 0}} {{loader : Loader Input}}
    {{main : ℕ}} {{claim : Input → Claim {{κ, μ}}}} (crates : List CrateCode)
    (v : IsVerified target limits system loader crates main claim)
    → Locate.check crates {id} Q.lang_{id} Q.typed_{id}
    → FromStored.evidence crates {id} known_{id} raw_{id} v
unfolding raw_{id} function_{id}
checked_{id} crates v placed =
    FromStored.initial crates {id} known_{id} raw_{id} v Q.lang_{id} Q.typed_{id}
        link_{id} machine_{id} placed labels_{id}
        (subst (λ c. Capture.check actual_{id} c ≡ true) (sym link_{id}) arguments_{id})
        (subst (λ c. Packing.faithful actual_{id} c (Packing.states actual_{id} c))
            (sym link_{id}) packing_{id})
'''
    return source


def substitute_poll(facts):
    """Change only the separate renderer's answer for one Future slot."""
    for rows in bodies(facts):
        future = dict(rows['lang'])['Future']
        names = {index: name for trait, index, name in rows['declares'] if trait == future}
        for impl, trait in rows['implements']:
            if trait != future:
                continue
            methods = {names[i]: (i, m) for x, i, m in rows['method'] if x == impl}
            if '"poll"' in methods and '"finish"' in methods:
                index, poll = methods['"poll"']
                _, finish = methods['"finish"']
                before = f'method {impl} {index} {poll}\n'
                after = f'method {impl} {index} {finish}\n'
                if before not in facts or poll == finish:
                    raise ValueError('invalid Future methods')
                return facts.replace(before, after, 1), poll, finish
    raise ValueError('no Future methods to substitute')


def check(work, headers, negative, kernels, *, facts=None):
    if facts is None:
        facts = fixtures(work)
    prepare(work)
    (work / 'Build.antt').write_text((ROOT / 'compiler/lower/tests/statement/specs/Build.antt').read_text())
    quotation = compiler_quote(facts)
    (work / 'Quoted.antt').write_text(quotation)
    raw = stored.IMPORTS + IMPORTS + ''.join(map(checked_body, bodies(facts)))
    (work / 'Raw.antt').write_text(raw)
    with (work / 'Lib.antt').open('a') as lib:
        lib.write('pub mod Build\npub mod Quoted\npub mod Raw\n')
    cmd = storage_command(work, headers)
    subprocess.run(cmd, cwd=ROOT, check=True)
    if not (work/'link.contracts.cache/Rattle-typed_link-specs.Raw.oantt').is_file():
        raise ValueError('missing language-item proofs')
    print('PASS compiler language items, method slots and coroutine_lowering')
    if kernels:
        names = re.findall(r'^pub (\w+)(?: \{κ μ\})? :', raw, re.M)
        if sum(name.startswith('machine_') for name in names) != len(bodies(facts)):
            raise ValueError('missing machine equality')
        check_kernels(work, ['Rattle-typed_link-specs.StorageLink.stored_bindings',
                             'Rattle-typed_link-specs.StorageLink.from_crate',
                             'Rattle-typed_link-specs.FromStored.initial',
                             'Rattle-typed_link-specs.Packing.sound',
                             'Rattle-typed_link-specs.Capture.initial',
                             'Rattle-typed_link-specs.Packing.aliased',
                             *('Rattle-typed_link-specs.Raw.' + name for name in names)])
    if negative:
        changed, poll, finish = substitute_poll(facts)
        (work / 'Quoted.antt').write_text(compiler_quote(changed))
        cmd[cmd.index('--output') + 1] = work / 'mutated.contracts'
        result = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        log = result.stderr + result.stdout
        if not result.returncode or not all(tag in log for tag in ('Raw.antt:', 'slot_', poll, finish)):
            raise ValueError(f'unexpected verdict for a substituted method {log[:1800]}')
        print('PASS rejected finish in the poll slot')
    return quotation


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--headers', type=Path)
    parser.add_argument('--negative', action='store_true')
    parser.add_argument('--kernels', action='store_true')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp), args.headers.resolve() if args.headers else None, args.negative, args.kernels)
