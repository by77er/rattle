#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check the actual LowersCoroutine contract against verified linked lookup."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from check import HERE, ROOT, project

sys.path.insert(0, str(HERE/'quote'))
from compiler_link import command


def prepare(work):
    project(work)
    lower = ROOT/'compiler/lower'
    context = (lower/'src/context.rt').read_text()
    # Generate the same Error and Lowered types without loading unrelated
    # lowering routines or their implementation proofs.
    declarations = context[context.index('#[derive'):context.index('impl Lowered')]
    (work/'link.rt').write_text('#![targets("x86_64-linux")]\nmod context;\n')
    (work/'context.rt').write_text('use base::ItemId;\n'
                                   'use mir::{PackedDeclaration, PackedFunction};\n'
                                   'use types::LangItem;\n' + declarations)
    modules = {}
    for name in ('Known', 'BuiltIn', 'Terms', 'Order', 'Lang', 'Refusals', 'Lowers'):
        modules[name] = (lower/'specs'/f'{name}.antt').read_text()
    for name in ('FrameTypes', 'FrameIndex', 'Published'):
        modules[name] = (work/'src'/f'{name}.antt').read_text()
    modules['StorageLink'] = (HERE/'StorageLink.antt').read_text()
    for name, source in modules.items():
        source = source.replace('Rattle.FrameMethods', 'Rattle.lower.specs.Lowers')
        source = source.replace('Rattle.lower.', 'Rattle.typed_link.')
        for local in ('FrameTypes', 'FrameIndex', 'Published'):
            source = source.replace(f'Rattle.{local}', f'Rattle.typed_link.specs.{local}')
        (work/f'{name}.antt').write_text(source)
    (work/'Lib.antt').write_text(''.join(f'pub mod {name}\n' for name in modules))


def check(work, headers, kernels, negative):
    prepare(work)
    cmd = command(work)
    deps = []
    for path in ('base/stack/stack', 'lemmas/std/std_lemmas', 'lemmas/goals/goal_lemmas',
                 'encoding/encoding', 'mir/mir'):
        deps.extend(['--contracts', f'bazel-bin/compiler/{path}.contracts'])
    stems = [headers/name if headers else ROOT/'bazel-bin/compiler'/name/name
             for name in ('base', 'types', 'mir')]
    for stem in [*stems, ROOT/'bazel-bin/library/std/std']:
        deps.extend(['--interface', stem.with_suffix('.rti'),
                     '--codegen-interface', stem.with_suffix('.rtc')])
    at = cmd.index('--antt')
    subprocess.run(cmd[:at] + deps + cmd[at:], cwd=ROOT, check=True)
    if not (work/'link.contracts.cache/Rattle-typed_link-specs.StorageLink.oantt').is_file():
        raise ValueError('missing stored body proof')
    print('PASS LowersCoroutine implies linked methods and poll locals given placement')

    if kernels:
        inputs = cmd[:at] + deps
        caches = [str(inputs[i+1])+'.cache' for i, flag in enumerate(inputs) if flag == '--contracts']
        core = os.environ.get('ANTT_CORE', ROOT/'build/cargo/release/antt-core')
        statement = 'Rattle-typed_link-specs.StorageLink.stored_bindings'
        opts = [core, '--kernel', 'both', '--hashes', '-j', '2', '--process-memory', '9GiB',
                '--step-limit', '400000000000', '--memory-limit', '256GiB',
                '--arena-nodes', '4000000000', '--allow-native-ext', 'nat,char,string',
                '--allow-axioms', 'Prim.Axiom.lem,Prim.Axiom.ac', '--show', statement,
                'bazel-bin/compiler/front_logic', *caches, work/'link.contracts.cache']
        with (work/'listing').open('w+') as output:
            subprocess.run(opts, stdout=output, cwd=ROOT, check=True)
            output.seek(0)
            lines = [line.rstrip() for line in output if line.startswith((
                'kernel:', 'checked:', '-- content hash of the statement of ', '-- it rests on ', 'passed'))]
        if not ({'kernel: new', 'kernel: proved', 'passed'} <= set(lines)
                and sum(line.endswith('; axioms: none') for line in lines) == 1):
            raise ValueError(f'incomplete kernel evidence {lines}')
        print('\n'.join(lines))

    if negative:
        spec = work/'StorageLink.antt'
        source = spec.read_text()
        assert source.count('some lowered.machine.poll') == 1
        spec.write_text(source.replace('some lowered.machine.poll', 'some lowered.machine.finish'))
        bad = cmd[:at] + deps + cmd[at:]
        bad[bad.index('--output')+1] = work/'mutated.contracts'
        result = subprocess.run(bad, cwd=ROOT, capture_output=True, text=True)
        errors = result.stderr + result.stdout
        if not result.returncode or not all(tag in errors for tag in ('StorageLink.antt', 'poll', 'finish')):
            raise ValueError(f'unexpected result of changing the selected method {errors[-1400:]}')
        print('PASS substituted finish for poll rejected')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--headers', type=Path, help='flat directory of matching base, types and mir interfaces')
    parser.add_argument('--negative', action='store_true')
    parser.add_argument('--kernels', action='store_true')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        check(Path(folder), args.headers.resolve() if args.headers else None, args.kernels, args.negative)
