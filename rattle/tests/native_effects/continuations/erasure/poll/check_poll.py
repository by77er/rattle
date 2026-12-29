#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check both paths through an emitted await, including the real poll dispatcher."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from check import HERE, ROOT, project


def check_poll(work, kernels):
    src = project(work)
    config = work/'antt-project.json'
    mounts = json.loads(config.read_text())
    mounts['mounts']['RattleTrees'] = str(ROOT/'logic/semantics/trees')
    config.write_text(json.dumps(mounts))
    with (src/'Lib.antt').open('a') as lib:
        for module in ('Restore', 'Save', 'Tag'):
            lib.write(f'pub mod {module}\n')
            file = f'{module}.antt'
            (src/file).write_text((HERE/file).read_text())
        lib.write('pub mod Poll\n')
    proof = src/'Poll.antt'
    proof.write_text((HERE/'poll/Poll.antt').read_text())
    cache = work/'cache'
    env = dict(os.environ, ANTT_CACHE_DIR=str(cache))
    cmd = [os.environ.get('ANTT', ROOT/'build/antt'), 'check', '-j', '1', src]
    subprocess.run(cmd, env=env, check=True)
    if kernels:
        checker = os.environ.get('ANTT_CORE', ROOT/'build/cargo/release/antt-core')
        goals = ['Rattle.Poll.' + name for name in
                 ('shape', 'landing', 'first', 'resumed', 'accept', 'invoke', 'pending_arm',
                  'ready_arm', 'early_method', 'returned', 'request', 'pending', 'ready', 'poll', 'cycle')]
        output = subprocess.check_output(
            [checker, '--kernel', 'both', '--hashes', '--allow-native-ext', 'nat,char,string',
             *(arg for goal in goals for arg in ('--show', goal)), cache], text=True)
        rows = output.splitlines()
        names = [line.split('"')[1] for line in rows if line.startswith('-- content hash of the statement of ')]
        if (not {'kernel: new', 'kernel: proved', 'passed'} <= set(rows) or names != goals
                or sum(s.endswith('; axioms: none') for s in rows) != len(goals)):
            raise ValueError('incomplete poll kernel evidence')
        for line in rows:
            if line.startswith(('kernel:', 'checked:', '-- content hash of the statement of ',
                                '-- it rests on ', 'passed')):
                print(line)
    mutations = [
        ('next source ≡ env source', 'next source ≡ fresh source', 'cycle'),
        ('from_label state (body +++ rest) ≡ some (loads +++ child rest)',
         'from_label state (body +++ rest) ≡ some (child rest)', 'landing'),
        ('env 1 ≡ some cx', 'env 0 ≡ some cx', 'request'),
        ('S.drain put (suc (R.reads lang c ctx types final base expected xs))',
         'S.drain put (R.reads lang c ctx types final base expected xs)', 'pending'),
        ('pure (returning (aggregate own 0 (to_values [])))\n  returned',
         'pure (returning (aggregate own 1 (to_values [])))\n  returned', 'returned'),
        ('call callee [ child_value ] ty', 'call callee [ value ] ty', 'ready'),
        ('R.advance mem (suc (R.reads lang c ctx types mem base expected xs))',
         'R.advance mem (R.reads lang c ctx types mem base expected xs)', 'poll'),
    ]
    for original, mutation, goal in mutations:
        text = proof.read_text()
        if text.count(original) != 1:
            raise ValueError('stale poll mutation')
        proof.write_text(text.replace(original, mutation))
        result = subprocess.run(cmd, env=env, capture_output=True, text=True)
        proof.write_text(text)
        lines = (result.stdout + result.stderr).splitlines()
        if result.returncode != 1 or not any(
                f'{proof.name}:' in line and f'in `{goal}`' in line and
                ('TypeMismatch:' in line or 'RewriteNoOccurrence:' in line) for line in lines):
            raise ValueError('unexpected mutation result\n' + '\n'.join(lines[-24:]))
        print(f'PASS rejected mutation in {goal}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kernels', action='store_true')
    options = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        check_poll(Path(directory), options.kernels)
