#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check the frame type bridge against the compiler's declarative lowering."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]


def project(out):
    src = out/'src'
    src.mkdir()
    mounts = {k: str((ROOT/'logic/semantics'/v).resolve()) for k, v in
              [('RattleLanguage', 'language'), ('RattleDenotation', 'denotation')]}
    mounts.update(RattleGuarantees=str(ROOT/'logic/guarantees'),
                  RattleLemmas=str(ROOT/'compiler/lemmas'))
    mounts.update(std=str((ROOT/'antt/lib').resolve()), native=str((ROOT/'antt/lib/native').resolve()))
    (out/'antt-project.json').write_text(json.dumps({
        'name': 'Rattle', 'mounts': mounts, 'native-extensions': ['nat', 'char', 'string']
    }))
    (src/'Lib.antt').write_text('pub mod base\npub mod body\npub mod FrameTypes\npub mod FrameMethods\npub mod FrameIndex\npub mod Published\npub mod Locate\npub mod Cleanup\npub mod Entry\npub mod Dispatch\npub mod Labels\npub mod Numbering\n')
    for crate, modules in [('base', ['Text', 'Item']),
                           ('body', ['Types', 'Syntax', 'Moves', 'Intrinsics', 'Erasure',
                                     'Lowering', 'Coroutines', 'Checking'])]:
        folder = src/crate/'specs'
        folder.mkdir(parents=True)
        (folder.parent/'specs.antt').write_text(''.join(f'pub mod {m}\n' for m in modules))
        (src/(crate+'.antt')).write_text('pub mod specs\n')
        for name in modules:
            file = name+'.antt'
            text = (ROOT/'compiler'/crate/'specs'/file).read_text()
            if name == 'Checking':
                # Expose the existing ordinal check in this spec slice.
                old = 'abbrev has_states_from :'
                if text.count(old) != 1:
                    raise ValueError('changed coroutine numbering predicate')
                text = text.replace(old, 'abbrev pub has_states_from :')
            if name == 'Types':
                # The four children prove storage properties for generated
                # implementation types and are outside the spec-only slice.
                for child in ('Ranged', 'RangedStructureLowering', 'Function', 'FunctionCoroutine'):
                    line = f'pub mod {child}\n'
                    if text.count(line) != 1:
                        raise ValueError('changed type module declaration')
                    text = text.replace(line, '')
            (folder/file).write_text(text)
    (src/'FrameTypes.antt').write_text((HERE/'FrameTypes.antt').read_text())
    # Reuse the exact emitted method list and the existing index proofs.
    # Only the latter's private insertion lemma needs wider visibility.
    lowers = (ROOT/'compiler/lower/specs/Lowers.antt').read_text()
    methods = lowers[lowers.index('abbrev pub method_id :'):lowers.index('pub record LowersCoroutine ')]
    (src/'FrameMethods.antt').write_text("""from Prim.Native.Nat use ℕ
from Rattle.base.specs.Item use child_id
from Rattle.body.specs.Coroutines use StateMachine
from RattleLemmas.Text use codes
use RattleLanguage.Syntax as Mir
from std.List use List, [], ◌++◌, ◌∷◌
from std.Option use some, none
""" + methods)
    indexing = (ROOT/'logic/statements/src/Linking/Indexing.antt').read_text()
    parts = (indexing[:indexing.index('mod Indexing ')] +
             indexing[indexing.index('from Prim.Native.Nat'):indexing.index('  abbrev pub index_of')] +
             indexing[indexing.index('  abbrev unless'):indexing.index('  pub find-index_of')])
    parts = ''.join(line for line in parts.splitlines(True)
                    if not line.startswith(('from RattleContracts.', 'from RattleSpecs.', 'from std.List')))
    parts = parts.replace('entry, find, find_along, insert, insert_along', 'entry, find_along, insert_along')
    (src/'FrameIndex.antt').write_text(parts.replace('  finds_it :', '  pub finds_it :'))
    (src/'Published.antt').write_text((HERE/'Published.antt').read_text())
    (src/'Locate.antt').write_text((HERE/'Locate.antt').read_text())
    (src/'Cleanup.antt').write_text((HERE/'Cleanup.antt').read_text())
    (src/'Entry.antt').write_text((HERE/'Entry.antt').read_text())
    (src/'Dispatch.antt').write_text((HERE/'Dispatch.antt').read_text())
    (src/'Labels.antt').write_text((HERE/'Labels.antt').read_text())
    (src/'Numbering.antt').write_text((HERE/'Numbering.antt').read_text())
    return src


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kernels', action='store_true', help='also recheck with both kernels')
    options = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        src = project(work)
        cache = work/'cache'
        cmd = [os.environ.get('ANTT', ROOT/'build/antt'), 'check', '-j', '1', src]
        env = dict(os.environ, ANTT_CACHE_DIR=str(cache))
        subprocess.run(cmd, env=env, check=True)
        if options.kernels:
            checker = os.environ.get('ANTT_CORE', ROOT/'build/cargo/release/antt-core')
            output = subprocess.check_output([
                checker, '--kernel', 'both', '--hashes', '--allow-native-ext', 'nat,char,string',
                '--show', 'Rattle.FrameTypes.machine_local',
                '--show', 'Rattle.FrameTypes.witness_targets',
                '--show', 'Rattle.Published.verified_local',
                '--show', 'Rattle.Locate.sound',
                '--show', 'Rattle.Locate.fully_linked',
                '--show', 'Rattle.Cleanup.linked',
                '--show', 'Rattle.Entry.linked',
                '--show', 'Rattle.Dispatch.linked',
                '--show', 'Rattle.Numbering.ordered',
                '--show', 'Rattle.Labels.linked', cache], text=True)
            lines = output.splitlines()
            if (not {'kernel: new', 'kernel: proved', 'passed'} <= set(lines)
                    or sum(s.endswith('; axioms: none') for s in lines) != 10):
                raise ValueError('incomplete kernel evidence')
            for line in lines:
                if line.startswith(('kernel:', 'checked:', '-- content hash of the statement of ',
                                    '-- it rests on ', 'passed')):
                    print(line)

        for name, before, after, theorem in [
                ('FrameTypes.antt', 'in_local ↦ erase lang c.function.table d.ty',
                 'in_local ↦ M.non_null', 'local_type'),
                ('FrameTypes.antt', 'targets linked ≡ some (method w 0, method w 1)\n  witness_targets',
                 'targets linked ≡ some (method w 1, method w 0)\n  witness_targets', 'witness_targets'),
                ('Published.antt', '(codes "poll")', '(codes "finish")', 'published'),
                ('Published.antt', 'lookup first.0 ≡ some first.1', 'lookup 0 ≡ some first.1', 'block'),
                ('Cleanup.antt', 'M.arm [ state ]', 'M.arm [ state + 1 ]', 'dispatch_arms'),
                ('Entry.antt', 'M.constant C.u32 0 ∷', 'M.constant C.u32 1 ∷', 'created'),
                ('Entry.antt', 'M.copy (C.local_of lang c x)', 'M.copy 0', 'save_eq'),
                ('Dispatch.antt', 'run_body ctx types body locals', 'run_body ctx types M.skip locals', 'first'),
                ('Dispatch.antt', 'run_body ctx types (or_abort none) locals\n',
                 'run_body ctx types M.skip locals\n', 'finished'),
                ('Dispatch.antt', 'h offset = C.return_unit', 'h offset = M.skip', 'done'),
                ('Dispatch.antt', 'rest h.2 h.3.1.1.1 n\n',
                 'rest h.2 h.3.1.1.1 (suc n)\n', 'done'),
                ('Labels.antt', 'id ≡ k × from_label', 'id ≡ k + 1 × from_label', 'sound'),
                ('Labels.antt', 'present (single (M.label 0)) 2',
                 'present (single (M.label 0)) 1', 'missing')]:
            path = src/name
            source = path.read_text()
            if source.count(before) != 1:
                raise ValueError('stale negative control')
            path.write_text(source.replace(before, after))
            result = subprocess.run(cmd, env=env, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, text=True)
            path.write_text(source)
            mismatch = any('TypeMismatch:' in line and f'in `{theorem}`' in line
                           for line in result.stdout.splitlines())
            if result.returncode != 1 or not mismatch:
                raise ValueError(result.stdout)
            print(f'PASS rejected mutation in {theorem}')


if __name__ == '__main__':
    main()
