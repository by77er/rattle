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
    for name in ('FrameTypes', 'FrameIndex', 'Published', 'Locate', 'Cleanup', 'Entry', 'Dispatch', 'Labels'):
        modules[name] = (work/'src'/f'{name}.antt').read_text()
    modules['FramePlan'] = (HERE.parents[1]/'semantics/src/FramePlan.antt').read_text()
    modules['Packing'] = (HERE/'Packing.antt').read_text()
    modules['Capture'] = (HERE/'Capture.antt').read_text()
    modules['StorageLink'] = (HERE/'StorageLink.antt').read_text()
    modules['FromStored'] = (HERE/'FromStored.antt').read_text()
    for name, source in modules.items():
        source = source.replace('Rattle.FrameMethods', 'Rattle.lower.specs.Lowers')
        source = source.replace('Rattle.lower.', 'Rattle.typed_link.')
        for local in ('FramePlan', 'Packing', 'Capture', 'FrameTypes', 'FrameIndex', 'Published', 'Locate', 'Cleanup', 'Entry', 'Dispatch', 'Labels'):
            source = source.replace(f'Rattle.{local}', f'Rattle.typed_link.specs.{local}')
        (work/f'{name}.antt').write_text(source)
    (work/'Lib.antt').write_text(''.join(f'pub mod {name}\n' for name in modules))


def storage_command(work, headers):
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
    return cmd[:at] + deps + cmd[at:]


def check_kernels(work, statements):
    # The elaborator resolves contract references by name. The kernels
    # install each cache in sequence, including transitive dependencies.
    libraries = ('core', 'os', 'access', 'global', 'alloc', 'heap', 'std')
    caches = [f'bazel-bin/library/{lib}/{lib}.contracts.cache' for lib in libraries]
    order = ('lemmas/std/std_lemmas', 'lemmas/goals/goal_lemmas', 'limits/limits',
             'base/base', 'base/stack/stack', 'base/memo/memo', 'base/walk/walk',
             'encoding/encoding', 'pool/pool', 'pool/parallel/parallel', 'syntax/syntax',
             'types/types', 'body/body', 'mir/mir')
    caches.extend(f'bazel-bin/compiler/{stem}.contracts.cache' for stem in order)
    core = os.environ.get('ANTT_CORE', ROOT/'build/cargo/release/antt-core')
    selected = [arg for statement in statements for arg in ('--show', statement)]
    opts = [core, '--kernel', 'both', '--hashes', '-j', '2', '--process-memory', '9GiB',
            '--step-limit', '400000000000', '--memory-limit', '256GiB',
            '--arena-nodes', '4000000000', '--allow-native-ext', 'nat,char,string',
            '--allow-axioms', 'Prim.Axiom.lem,Prim.Axiom.ac', *selected,
            'bazel-bin/compiler/front_logic', *caches, work/'link.contracts.cache']
    if not statements or len(set(statements)) != len(statements):
        raise ValueError('expected distinct kernel statements')
    # A full listing repeats the dependency graph for every selected goal.
    # Stream it once so only the hashes and axiom reports occupy memory.
    with subprocess.Popen(opts, stdout=subprocess.PIPE, cwd=ROOT, text=True) as checker:
        lines = []
        for line in checker.stdout:
            if line.startswith(('kernel:', 'checked:', '-- content hash of the statement of ',
                                '-- it rests on ', 'passed')):
                lines.append(line.rstrip())
        if checker.wait():
            raise subprocess.CalledProcessError(checker.returncode, opts)
    if not ({'kernel: new', 'kernel: proved', 'passed'} <= set(lines)
            and sum(line.endswith('; axioms: none') for line in lines) == len(statements)
            and [line.split('"')[1] for line in lines if line.startswith('-- content hash')] == list(statements)):
        raise ValueError(f'incomplete kernel evidence {lines}')
    print('\n'.join(lines))


def check(work, headers, kernels, negative):
    prepare(work)
    cmd = storage_command(work, headers)
    subprocess.run(cmd, cwd=ROOT, check=True)
    if not (work/'link.contracts.cache/Rattle-typed_link-specs.StorageLink.oantt').is_file():
        raise ValueError('missing stored body proof')
    print('PASS LowersCoroutine implies linked methods and poll locals given placement')

    if kernels:
        check_kernels(work, ['Rattle-typed_link-specs.StorageLink.stored_bindings',
                             'Rattle-typed_link-specs.StorageLink.from_crate',
                             'Rattle-typed_link-specs.FromStored.initial',
                             'Rattle-typed_link-specs.Packing.sound',
                             'Rattle-typed_link-specs.Capture.initial',
                             'Rattle-typed_link-specs.Packing.aliased'])

    if negative:
        spec = work/'StorageLink.antt'
        source = spec.read_text()
        assert source.count('some lowered.machine.poll') == 2
        spec.write_text(source.replace('some lowered.machine.poll', 'some lowered.machine.finish', 1))
        bad = cmd.copy()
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
