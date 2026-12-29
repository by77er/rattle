#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Exercise declarative lowering on compiler-produced typed bodies."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from render import HERE, PRELUDE, ROOT, extract
sys.path.insert(0, str(HERE.parent))
from check import project


def make_input(work):
    core = ROOT / 'bazel-bin/library/core/core'
    runtime = work / 'resumable'
    source = work / 'input.rt'
    subprocess.run([os.environ.get('RATTLE', ROOT / 'build/effects'), 'interface',
                    '--threads', '1', '--crate-name', 'resumable', '--library-crates', 'core',
                    '--interface', core.with_suffix('.rti'),
                    '--codegen-interface', core.with_suffix('.rtc'),
                    '--output', runtime.with_suffix('.rti'),
                    '--codegen-output', runtime.with_suffix('.rtc'),
                    ROOT / 'effects/resumable/src/lib.rt'], check=True)
    subprocess.run([sys.executable, '-B', ROOT / 'compiler/cli/scoped/suspend.py',
                    '--crate', 'input', ROOT / 'tests/native_effects/resumable/input.rt',
                    '-o', source, '--summary', work / 'input.json'], check=True)
    return source, runtime


def make_handled(work, source, runtime):
    core = ROOT / 'bazel-bin/library/core/core'
    provider = work / 'input'
    client = work / 'handled.rt'
    fixture = ROOT / 'tests/native_effects/resumable'
    subprocess.run([os.environ.get('RATTLE', ROOT / 'build/effects'), 'interface',
                    '--threads', '1', '--crate-name', 'input', '--library-crates', 'core',
                    '--interface', core.with_suffix('.rti'),
                    '--codegen-interface', core.with_suffix('.rtc'),
                    '--interface', runtime.with_suffix('.rti'),
                    '--codegen-interface', runtime.with_suffix('.rtc'),
                    '--output', provider.with_suffix('.rti'),
                    '--codegen-output', provider.with_suffix('.rtc'), source], check=True)
    subprocess.run([sys.executable, '-B', ROOT / 'compiler/cli/scoped/suspend.py',
                    '--crate', 'app', fixture / 'handled.rt', '-o', client,
                    '--dep', 'input', fixture / 'input.rt', work / 'input.json'], check=True)
    return client, provider


def input_body(work):
    source, runtime = make_input(work)
    result = extract(source, crate='input', dependencies=[runtime])
    if result.count('S.await ') != 1 or result.count('abbrev pub typed_') != 1:
        raise ValueError('expected one suspension in parse')
    for expected in ('S.call ', 'T.built_in_marker ', 'T.lifetime_outlives ', 'S.cast ', 'M.add M.strict'):
        if expected not in result:
            raise ValueError(f'missing parse operation {expected}')
    return result


def verify(work):
    source = ROOT / 'tests/native_effects/correspondence/loans.rt'
    quoted = extract(source)
    if quoted.count('S.await ') != 2 or quoted.count('abbrev pub typed_') != 2:
        raise ValueError('expected both bodies and both suspension points')
    quoted += input_body(work).removeprefix(PRELUDE)
    src = project(work)
    with (src / 'Lib.antt').open('a') as lib:
        lib.write('pub mod Quoted\n')
    test = src / 'Quoted.antt'
    test.write_text(quoted)
    cmd = [os.environ.get('ANTT', ROOT / 'build/antt'), 'check', '-j', '1', '--no-cache', test]
    subprocess.run(cmd, check=True)

    # An impossible field must make lower_coroutine return none. Check
    # failure at the equality, so a parser error cannot pass this test.
    invalid = quoted.replace('fields = (0 ∷', 'fields = (99999 ∷', 1)
    if invalid == quoted:
        raise ValueError('missing field to mutate')
    test.write_text(invalid)
    result = subprocess.run(cmd, capture_output=True, text=True)
    log = result.stderr + result.stdout
    if not result.returncode or 'TypeMismatch' not in log or 'lowers_' not in log:
        raise ValueError(f'expected lowering rejection, got {log}')
    print('PASS lowered tick, choose and generated parse, rejected missing frame field')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        verify(Path(tmp))
