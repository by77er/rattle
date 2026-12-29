#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Prove the counted exchange, bind its linked frames, and exercise slot reuse."""
import argparse
import os
import re
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(ROOT / 'compiler/cli/requests'))
import calls
import enforce
import frame_binding

APP = HERE / 'src/main.rt'
SOURCES = [('resumable', ROOT / 'effects/resumable/src/lib.rt'), ('app', APP)]


def reject_replay(work):
    source = APP.read_text()
    guard = 'if reply.serial != *issued { return false; }'
    if source.count(guard) != 1:
        raise ValueError('cannot locate the serial check')
    mutated = work / 'replay.rt'
    mutated.write_text(source.replace(guard, ''))
    logic = (enforce.HERE / 'tests/logic.args').read_text().splitlines()
    cmd = [enforce.COMPILER, 'theorem', '--threads', '1', '--crate-name', 'app',
           '--library-crates', 'core', '--output', work / 'replay.theorem', '--untracked', *logic]
    for base in [Path('bazel-bin/library/core/core'), work / 'resumable']:
        cmd += ['--interface', base.with_suffix('.rti'),
                '--codegen-interface', base.with_suffix('.rtc'),
                '--contracts', base.with_suffix('.contracts')]
    result = subprocess.run([*cmd, *enforce.modules(APP, 'proofs', '--antt'), mutated],
                            stderr=subprocess.PIPE, text=True)
    if (not result.returncode or 'error: `exchange` has goals' not in result.stderr
            or 'exchange-returns-goal' not in result.stderr):
        raise ValueError(f'unexpected replay verdict\n{result.stderr}')
    print('removing the serial guard failed the exchange return proof')


def check_sites(projections, proof):
    names = {}
    frames = {}
    for path in projections:
        for row in path.read_text().splitlines():
            if row.startswith('fn\t'):
                _, key, name = row.split('\t')
                names[name] = int(key)
        frames.update(frame_binding.frames(path.with_suffix('.frames').read_text()))
    chain = ['app::batch', 'app::exchange', 'resumable::impl-Port-Q-R::request_counted']
    for index, name in enumerate(chain):
        sites = frames[names[name]]['await']
        if len(sites) != 1 or sites[0][0] != '1':
            raise ValueError(f'{name} must have exactly one await at label 1')
        poll = names[name + '::future::impl-Future::poll']
        for claim in ('typed', 'binding', 'cleanup', 'cancel_storage', 'sites'):
            if f'pub {claim}_{poll} :' not in proof:
                raise ValueError(f'{name} missing {claim}')
        if index + 1 < len(chain):
            target = names[chain[index + 1]]
            marks = proof.split(f'pub sites_{poll} :', 1)[1].split(f'sites_{poll} =', 1)[0]
            calls_to_child = re.findall(rf'named_call [0-9]+ {target} ', marks)
            if len(calls_to_child) != 1 or (index == 0 and 'entering_loop' not in marks):
                raise ValueError(f'unexpected linked call sites in {name}')


def audit(work, theorems):
    projections = [work / f'{name}.ir' for name, _ in SOURCES]
    module = work / 'Freshness.antt'
    proof = calls.standalone(projections, bind_frames=True)
    check_sites(projections, proof)
    module.write_text(proof + '\n' + (HERE / 'Revoke.antt.in').read_text()
                      + '\n' + (HERE / 'Terminal.antt.in').read_text())
    binary = work / 'checked'
    result = subprocess.run(['bash', enforce.HERE / 'verdict.sh', binary, module,
                             '--threads', '1', '--crate-name', 'app',
                             *enforce.linux_logic(), *theorems], stderr=subprocess.PIPE, text=True)
    if (result.returncode or enforce.AUDIT not in result.stderr.splitlines()
            or binary.with_suffix('.axioms').exists()):
        raise ValueError(f'no unconditional audited verdict\n{result.stderr}')
    subprocess.run([binary], timeout=15, check=True)
    print('native reuse, cancellation, replay and exhaustion cases passed')


def reject_reentry(work):
    # Only these deliberately broken runtimes use the unproved builder.
    runtime = SOURCES[0][1]
    for clause, status in [('None', 9), ('Route::Cancel', 10)]:
        source = runtime.read_text()
        mark = f'{clause} => {{\n                        self.terminal = true;'
        if source.count(mark) != 1:
            raise ValueError(f'cannot locate refusal for {clause}')
        folder = work / f'reenter-{status}'
        shutil.copytree(runtime.parent, folder)
        mutated = folder / runtime.name
        mutated.write_text(source.replace(mark, f'{clause} => {{'))
        exe = folder / 'mutant'
        subprocess.run([enforce.COMPILER, 'build', '--unproved', '--threads', '1',
                        '--crate-name', 'app', '--output', exe, '--library-crates', 'core',
                        'core=library/core/src/lib.rt', f'resumable={mutated},core',
                        f'app={APP},core,resumable'], check=True)
        code = subprocess.run([exe], timeout=15).returncode
        if code != status:
            raise ValueError(f'{clause} expected reentry exit {status}, got {code}')
        print(f'{clause} missing terminal write detected on repeat poll')


def check(work):
    _, theorems = enforce.build(work, SOURCES, ['core'], bind_frames=True)
    audit(work, theorems)
    reject_replay(work)
    reject_reentry(work)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--extractor', type=Path)
    args = parser.parse_args()
    if args.extractor:
        enforce.EXTRACTOR = args.extractor.resolve(strict=True)
    os.chdir(ROOT)
    with tempfile.TemporaryDirectory(prefix='freshness-') as directory:
        check(Path(directory))
