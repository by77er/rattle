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
    mounts.update(std=str((ROOT/'antt/lib').resolve()), native=str((ROOT/'antt/lib/native').resolve()))
    (out/'antt-project.json').write_text(json.dumps({
        'name': 'Rattle', 'mounts': mounts, 'native-extensions': ['nat', 'char', 'string']
    }))
    (src/'Lib.antt').write_text('pub mod base\npub mod body\npub mod FrameTypes\n')
    for crate, modules in [('base', ['Text', 'Item']),
                           ('body', ['Types', 'Syntax', 'Moves', 'Intrinsics', 'Erasure',
                                     'Lowering', 'Coroutines'])]:
        folder = src/crate/'specs'
        folder.mkdir(parents=True)
        (folder.parent/'specs.antt').write_text(''.join(f'pub mod {m}\n' for m in modules))
        (src/(crate+'.antt')).write_text('pub mod specs\n')
        for name in modules:
            file = name+'.antt'
            text = (ROOT/'compiler'/crate/'specs'/file).read_text()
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
                '--show', 'Rattle.FrameTypes.witness_targets', cache], text=True)
            lines = output.splitlines()
            if (not {'kernel: new', 'kernel: proved', 'passed'} <= set(lines)
                    or sum(s.endswith('; axioms: none') for s in lines) != 2):
                raise ValueError('incomplete kernel evidence')
            for line in lines:
                if line.startswith(('kernel:', 'checked:', '-- content hash of the statement of ',
                                    '-- it rests on ', 'passed')):
                    print(line)

        path = src/'FrameTypes.antt'
        source = path.read_text()
        for before, after, theorem in [
                ('in_local ↦ erase lang c.function.table d.ty', 'in_local ↦ M.non_null', 'local_type'),
                ('targets linked ≡ some (method w 0, method w 1)\n  witness_targets',
                 'targets linked ≡ some (method w 1, method w 0)\n  witness_targets', 'witness_targets')]:
            if source.count(before) != 1:
                raise ValueError('stale negative control')
            path.write_text(source.replace(before, after))
            result = subprocess.run(cmd, env=env, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, text=True)
            if result.returncode != 1 or f'TypeMismatch: in `{theorem}`' not in result.stdout:
                raise ValueError(result.stdout)
            print(f'PASS rejected mutation in {theorem}')


if __name__ == '__main__':
    main()
