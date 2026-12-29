#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check suspension and cancellation against the actual async checker."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
GOALS = ['Recovery.Loans.' + name for name in
         ('alive', 'retain', 'resume', 'cancel', 'checked', 'unpolled', 'parked',
          'consumed', 'unavailable', 'no_second_drop', 'no_reborrow', 'after_drop', 'after_finish')]


def check(work, kernels):
    base = ROOT/'logic/checker'
    config = json.loads((base/'antt-project.json').read_text())
    config['mounts'] = {k: str((base/v).resolve()) for k, v in config['mounts'].items()}
    config['mounts']['RattleChecker'] = str(base)
    config['name'] = 'Recovery'
    (work/'antt-project.json').write_text(json.dumps(config))
    src = work/'src'
    src.mkdir(exist_ok=True)
    (src/'Lib.antt').write_text('pub mod Loans\n')
    proof = src/'Loans.antt'
    original = (HERE/'Loans.antt').read_text()
    proof.write_text(original)
    cache = work/'cache'
    env = dict(os.environ, ANTT_CACHE_DIR=str(cache))
    cmd = [os.environ.get('ANTT', ROOT/'build/antt'), 'check', '-j', '1', src]
    subprocess.run(cmd, env=env, check=True)
    if kernels:
        core = os.environ.get('ANTT_CORE', ROOT/'build/cargo/release/antt-core')
        output = subprocess.check_output(
            [core, '--kernel', 'both', '--hashes', '-j', '1', '--allow-native-ext', 'nat,char,string',
             *(arg for name in GOALS for arg in ('--show', name)), cache], text=True)
        rows = output.splitlines()
        names = [line.split('"')[1] for line in rows if line.startswith('-- content hash of the statement of ')]
        if (names != GOALS or not {'kernel: new', 'kernel: proved', 'passed'} <= set(rows)
                or sum(s.endswith('; axioms: none') for s in rows) != len(GOALS)):
            raise ValueError('incomplete loan evidence')
        print(output)
    for before, after, name in [
        ('is_alive P canceled region', 'is_alive P canceled []', 'alive'),
        ('found no_binding canceled.variables x\n  cancel', 'found no_binding canceled.variables 0\n  cancel', 'cancel'),
        ('d.parameters d.on_cancel)', 'd.parameters d.steps)', 'unpolled'),
        ('(drop_pinned x type next) spent', '(drop_pinned x type next) s', 'no_second_drop'),
        ('(borrow_pinned dst k key x) spent', '(borrow_pinned dst k key x) s', 'no_reborrow'),
        ('measured false it.on_cancel', 'measured true it.on_cancel', 'parked'),
    ]:
        if original.count(before) != 1:
            raise ValueError('stale mutation for ' + name)
        proof.write_text(original.replace(before, after))
        try:
            result = subprocess.run(cmd, env=env, capture_output=True, text=True)
        finally:
            proof.write_text(original)
        output = result.stderr + result.stdout
        if result.returncode != 1 or not any(
                'Loans.antt:' in row and 'TypeMismatch:' in row and f'in `{name}`' in row
                for row in output.splitlines()):
            raise ValueError('unexpected mutation verdict\n' + output[-1400:])
        print('PASS rejected mutation in ' + name)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kernels', action='store_true')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        check(Path(folder), args.kernels)
