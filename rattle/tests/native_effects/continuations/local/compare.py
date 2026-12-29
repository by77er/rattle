#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compare linked local binaries against the post-guard settlement controls."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(Path('compiler/cli/scoped').resolve()))
import control
import samples
from combined import LocalProgram

BASE = HERE.parent / 'results/d37a27ad7'
COMPILER = Path('build/effects')
CORE = Path('bazel-bin/library/core/core')
LOGIC = Path('compiler/cli/requests/tests/logic.args')


def check(path, expected):
    if samples.executable_hash(path) != expected:
        raise ValueError(f'changed input {path}')


def build(folder, name, code):
    source = folder / f'{name}.rt'
    source.write_text(code)
    binary = folder / name
    theorem = source.with_suffix('.theorem')
    logic = LOGIC.read_text().splitlines()
    host = [*logic[:-2], '--logic', 'RattleLinuxHost=logic/linux/host/src',
            '--checked-logic', 'bazel-bin/bazel/checked_linux_logic']
    host[1] = 'bazel-bin/bazel/linux_logic.hashes'
    args = ['--crate-name', 'app', '--threads', '1']
    deps = ['--library-crates', 'core', '--interface', CORE.with_suffix('.rti'),
            '--codegen-interface', CORE.with_suffix('.rtc'),
            '--contracts', CORE.with_suffix('.contracts')]
    subprocess.run([COMPILER, 'theorem', *args, *deps, *logic, '--untracked',
                    '--antt', 'Lib.antt=effects/proofs/Lib.antt', '--output', theorem, source],
                   check=True)
    subprocess.run([COMPILER, 'verdict', *args, *host, '--output', binary,
                    CORE.with_suffix('.theorem'), theorem], check=True)
    if binary.with_suffix('.axioms').exists():
        raise ValueError('conditional verdict')
    subprocess.run([binary], check=True, timeout=30)
    return dict(generated_sha256=samples.executable_hash(source),
                binary_sha256=samples.executable_hash(binary), bytes=binary.stat().st_size,
                answer_names=control.study.answers(Path(str(theorem) + '.cache')))


def inputs():
    reference = json.loads((BASE / 'reference.json').read_text())
    check(COMPILER, reference['tool_sha256']['effects'])
    for path, digest in reference['artifact_sha256'].items():
        check(Path(path), digest)
    for stage in (4, 5):
        for trace in (True, False):
            suffix = '-trace' if trace else ''
            key = f'{stage}-channel{suffix}'
            source = control.source('channel', stage, trace)
            if sha256(source.encode()).hexdigest() != reference['source_sha256'][key]:
                raise ValueError(f'changed workload {key}')
            yield key, f'{stage}-local{suffix}', LocalProgram(source).emit()


def prepare(folder):
    folder.mkdir()
    builds = {}
    for _, name, code in inputs():
        print(name, flush=True)
        builds[name] = build(folder, name, code)
        (folder / 'builds.json').write_text(json.dumps(builds, indent=2) + '\n')


def measure(folder, reference):
    original = json.loads((BASE / 'builds.json').read_text())
    builds = json.loads((folder / 'builds.json').read_text())
    for key, name, code in inputs():
        check(reference / key, original[key]['binary_sha256'])
        check(folder / name, builds[name]['binary_sha256'])
        if sha256(code.encode()).hexdigest() != builds[name]['generated_sha256']:
            raise ValueError('local generation changed')
        for exe in (reference / key, folder / name):
            subprocess.run([exe.resolve()], check=True, timeout=30)
        if not key.endswith('-trace'):
            result = samples.measure(reference / key, folder / name,
                                     workload=f'settlement-{key[0]}', gate='dispatch',
                                     cases=control.REPEATS * len(control.study.CASES))
            (folder / f'samples-{key[0]}.json').write_text(json.dumps(result, indent=2) + '\n')
            print(key, result['summary'], flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--measure-against', type=Path)
    args = parser.parse_args()
    if args.measure_against:
        measure(args.folder, args.measure_against)
    else:
        prepare(args.folder)
