#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Rebuild typed closure paths for the synchronous cross-crate source grammar."""
import argparse
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile

from stack import HERE, ROOT, elaborate, fixtures, generate, need

sys.path.insert(0, str(HERE.parent / 'erasure'))
from quote import render


def project(root):
    src = root / 'src'
    src.mkdir(exist_ok=True)
    mounts = dict(std=str((ROOT / 'antt/lib').resolve()), native=str((ROOT / 'antt/lib/native').resolve()),
                  RattleLanguage=str(ROOT / 'logic/semantics/language'))
    (root / 'antt-project.json').write_text(json.dumps({
        'name': 'TreeBudget', 'mounts': mounts, 'native-extensions': ['nat', 'char', 'string']}))
    for crate, modules in [('base', ['Text', 'Item']), ('body', ['Types', 'Syntax'])]:
        folder = src / crate / 'specs'
        folder.mkdir(parents=True, exist_ok=True)
        (folder.parent / 'specs.antt').write_text(''.join(f'pub mod {m}\n' for m in modules))
        (src / (crate + '.antt')).write_text('pub mod specs\n')
        for name in modules:
            f = name + '.antt'
            text = (ROOT / 'compiler' / crate / 'specs' / f).read_text()
            if name == 'Types':
                for child in ('Ranged', 'RangedStructureLowering', 'Function', 'FunctionCoroutine'):
                    text = text.replace(f'pub mod {child}\n', '')
            (folder / f).write_text(text.replace('from Rattle.', 'from TreeBudget.'))
    codes = (ROOT / 'compiler/lemmas/src/Text.antt').read_text()
    (src / 'Codes.antt').write_text('''from Prim.Native.Char use code
from Prim.Native.String use String, [] as empty, ◌∷◌ as cons
from Prim.Native.Nat use ℕ
from std.List use List, [], ◌∷◌
''' + codes[codes.index('abbrev pub codes :'):codes.index('char_of :')])
    (src / 'Spans.antt').write_text((HERE.parent / 'local/Spans.antt').read_text())
    (src / 'Receivers.antt').write_text((HERE / 'Receivers.antt').read_text())
    return src


def typed(groups):
    parts = ['''use TreeBudget.body.specs.Syntax as S
use TreeBudget.body.specs.Types as T
use RattleLanguage.Syntax as M
from TreeBudget.Receivers use paths
''']
    for group in groups:
        text = render.quote(group)
        parts.append(text[text.index('abbrev pub typed_'):text.index('pub lowers_')])
    return '\n'.join(parts)


def units(groups):
    return render.seq(f'({g["stack"][0][0]}, typed_{g["stack"][0][0]})' for g in groups)


def claims(src, modules, provider, app):
    # The very same units appear in spans and the receiver evidence.
    for k, v in modules.items():
        if k != 'StackWitness':
            (src / (k + '.antt')).write_text(v.replace('from direct.', 'from TreeBudget.'))
    text = modules['StackWitness'].replace('from direct.', 'from TreeBudget.')
    imports, proof = text.split('pub checked :')
    imports = re.sub(r'from std.Bool use (?:true|false)\n', 'from std.Bool use true, false\n', imports)
    return imports + typed(provider + app) + 'pub checked :' + proof + f'''
pub verified : paths checked {units(provider)} {units(app)}
unfolding TreeBudget.base.specs.Item.child_id
verified = ((refl, refl), refl)
'''


def examples():
    yield from fixtures()
    # A longer chain verifies the numbering formula on an intermediate scope.
    inner = 'handle { input::parse() } with { input::Input.read() => Some(29), }; input::parse()'
    third = (HERE / 'shadow.rt').read_bytes().decode().replace('input::parse()', inner, 1)
    provider = (HERE.parent.parent / 'resumable/input.rt').read_bytes().decode()
    yield 'Triple', generate(provider, third)


def interface(root):
    core = ROOT / 'bazel-bin/library/core/core'
    subprocess.run([os.environ.get('RATTLE', ROOT / 'build/effects'), 'interface', '--threads', '1',
                    '--crate-name', 'input', '--library-crates', 'core',
                    '--interface', str(core) + '.rti', '--codegen-interface', str(core) + '.rtc',
                    '--output', root / 'input.rti', '--codegen-output', root / 'input.rtc',
                    root / 'input.rt'], check=True)
    return root / 'input'


def write(root):
    src = project(root)
    names = []
    for name, modules in examples():
        # Compile the exact two strings that index the source proof.
        _, _, left, right = [json.loads(line) for line in modules['StackWitness'].splitlines()
                             if line.strip().startswith('"')]
        (root / 'input.rt').write_bytes(left.encode())
        (root / 'app.rt').write_bytes(right.encode())
        input_stem = interface(root)
        provider = render.collect(root / 'input.rt', crate='input', stack=True)
        app = render.collect(root / 'app.rt', stack=True, dependencies=[input_stem])
        text = claims(src, modules, render.bodies(provider, header='stack'), render.bodies(app, header='stack'))
        (src / f'{name}.antt').write_text(text)
        names.append(name)
    (src / 'Lib.antt').write_text(''.join(f'pub mod {m}\n' for m in
        ['base', 'body', 'Codes', 'Grammar', 'Projection', 'StackSource', 'Spans', 'Receivers', *names]))
    return names


def kernels(root, names, claims=('verified',)):
    checker = os.environ.get('ANTT_CORE', ROOT / 'build/cargo/release/antt-core')
    selected = [word for name in names for claim in claims for word in ('--show', f'TreeBudget.{name}.{claim}')]
    result = subprocess.run([checker, '--kernel', 'both', '--hashes', '--allow-native-ext',
                             'nat,char,string', *selected, root / 'cache'], check=True,
                            capture_output=True, text=True)
    lines = result.stdout.splitlines()
    need({'kernel: new', 'kernel: proved', 'passed'} <= set(lines)
         and sum(s.endswith('axioms: none') for s in lines) == len(names) * len(claims)
         and not re.search('not checked: [1-9]', result.stdout), 'incomplete kernel pass')
    for line in lines:
        if line.startswith(('kernel:', 'checked:', '-- content hash of the statement of ',
                            '-- it rests on ', 'passed')):
            print(line)


def variants():
    yield 'Handled', 'shared installation', 'S.borrow T.unique (S.variable 5)', 'S.borrow T.shared (S.variable 5)'
    yield 'Handled', 'lost action move', 'S.construct 0 ((S.move 11)', 'S.construct 0 ((S.copy 11)'
    yield 'Handled', 'different nominal adapter', 'T.impl 8444837019327567133', 'T.impl 8444837019327567134'
    yield 'Handled', 'generic forwarding changed', '0 ∷ 1 ∷ 2 ∷ 3 ∷ 4 ∷ []', '0 ∷ 1 ∷ 4 ∷ 3 ∷ 2 ∷ []'
    yield 'Handled', 'shared receiver at publication', 'S.assign 5 (S.borrow T.unique (S.deref (S.variable 0) 1)', 'S.assign 5 (S.borrow T.shared (S.deref (S.variable 0) 1)'
    yield 'Handled', 'misidentified tag', 'S.construct 0 ((S.move 6) ∷ (S.copy 4)', 'S.construct 0 ((S.move 5) ∷ (S.copy 4)'
    yield 'Shadow', 'wrong captured field', 'S.variable 0) 4) 0 3) 6)', 'S.variable 0) 4) 1 3) 6)'
    yield 'Shadow', 'wrong nested target', 'S.borrow T.unique (S.variable 8)', 'S.borrow T.unique (S.variable 7)'
    yield 'Shadow', 'wrong restored operand', 'S.move 19) ∷ []', 'S.move 14) ∷ []'
    yield 'Shadow', 'wrapper uses different arm', 'S.borrow T.shared (S.variable 7)', 'S.borrow T.shared (S.variable 8)'
    yield 'Counted', 'doubled charge', 'M.add M.strict) (S.move 6) (S.constant 5 1)', 'M.add M.strict) (S.move 6) (S.constant 5 2)'
    yield 'Counted', 'counter and action swapped', 'S.move 7) ∷ (S.move 8)', 'S.move 8) ∷ (S.move 7)'


def mutations(root):
    for name, label, before, after in variants():
        path = root / 'src' / (name + '.antt')
        original = path.read_text()
        need(original.count(before) == 1, 'stale mutation ' + label)
        changed = original.replace(before, after)
        # The old span-only claim must still hold on the same mutation.
        only = changed.replace('from TreeBudget.Receivers use paths', 'from TreeBudget.Spans use covers')
        only = only.replace('verified : paths', 'verified : covers').replace('((refl, refl), refl)', '(refl, refl)')
        path.write_text(only)
        elaborate(root, check=True, capture_output=True)
        path.write_text(changed)
        result = elaborate(root, capture_output=True, text=True)
        log = result.stdout + result.stderr
        need(result.returncode and 'TypeMismatch: in `verified`' in log,
             f'expected a receiver mismatch for {label}\n{log[:1000]}')
        print('retained spans, rejected', label)
        path.write_text(original)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kernels', action='store_true')
    parser.add_argument('--mutations', action='store_true')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        names = write(root)
        elaborate(root, check=True)
        if args.kernels:
            kernels(root, names)
        if args.mutations:
            mutations(root)
