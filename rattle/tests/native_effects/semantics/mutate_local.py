#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check that plausible local-dispatch edits fail the relevant model proofs."""
import json
import os
from pathlib import Path
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent
EDITS = [
    ('missing charge', 'fs q s (suc n)', 'fs q s n', 'exact'),
    ('second charge', 'lift (next q s n)', 'lift (next q s (suc n))', 'follow'),
    ('second publication', 'relay i ∷ events', 'publish i ∷ events', 'step_cost'),
    ('wrong delimiter', 'refuse (suc n)', 'refuse n', 'forwarded_refusal'),
    ('lost state', 'forward (suc q), suc s', 'forward (suc q), s', 'forwarded_reply'),
    ('insufficient budget', 'dispatch (depth fs) fs q s (suc n)',
     'dispatch 0 fs q s (suc n)', 'exact'),
]


def check(folder):
    config = json.loads((HERE / 'antt-project.json').read_text())
    config['mounts'] = {k: str((HERE / v).resolve()) for k, v in config['mounts'].items()}
    (folder / 'antt-project.json').write_text(json.dumps(config))
    src = folder / 'src'
    src.mkdir()
    (src / 'Lib.antt').write_text('pub mod Continuations\npub mod LocalTransfer\n')
    (src / 'Continuations.antt').write_bytes((HERE / 'src/Continuations.antt').read_bytes())
    target = src / 'LocalTransfer.antt'
    text = (HERE / 'src' / target.name).read_text()
    cmd = [os.environ.get('ANTT', HERE.parents[2] / 'build/antt'), 'check', '-j', '1', target]
    env = dict(os.environ, ANTT_CACHE_DIR=str(folder / 'cache'))
    target.write_text(text)
    subprocess.run(cmd, check=True, env=env)
    for name, old, new, lemma in EDITS:
        if text.count(old) != 1:
            raise ValueError(f'{name}: stale mutation')
        target.write_text(text.replace(old, new))
        result = subprocess.run(cmd, env=env, capture_output=True, text=True)
        if not result.returncode or f'in `{lemma}`' not in result.stdout + result.stderr:
            raise ValueError(f'{name}: expected failure in {lemma}\n{result.stdout}{result.stderr}')
        print(f'{name} rejected by {lemma}')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp))
