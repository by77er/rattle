#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Exercise declarative lowering on compiler-produced typed bodies."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from render import HERE, ROOT, extract
sys.path.insert(0, str(HERE.parent))
from check import project


def verify(work):
    source = ROOT / 'tests/native_effects/correspondence/loans.rt'
    quoted = extract(source)
    if quoted.count('S.await ') != 2 or quoted.count('abbrev pub typed_') != 2:
        raise ValueError('expected both bodies and both suspension points')
    src = project(work)
    with (src / 'Lib.antt').open('a') as lib:
        lib.write('pub mod Quoted\n')
    test = src / 'Quoted.antt'
    test.write_text(quoted)
    cmd = [os.environ.get('ANTT', ROOT / 'build/antt'), 'check', '-j', '1', '--no-cache', test]
    subprocess.run(cmd, check=True)

    # An impossible field must make lower_coroutine return none. Check
    # failure at the equality, so a parser error cannot pass this test.
    invalid = quoted.replace('fields = (0 ∷', 'fields = (99999 ∷')
    if invalid == quoted:
        raise ValueError('missing field to mutate')
    test.write_text(invalid)
    result = subprocess.run(cmd, capture_output=True, text=True)
    log = result.stderr + result.stdout
    if not result.returncode or 'TypeMismatch' not in log or 'lowers_' not in log:
        raise ValueError(f'expected lowering rejection, got {log}')
    print('PASS lowered typed bodies, rejected missing frame field')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        verify(Path(tmp))
