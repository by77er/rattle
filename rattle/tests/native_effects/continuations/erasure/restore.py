#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check execution of the emitted frame save and restore code under explicit memory premises."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

from check import HERE, ROOT, project


def check_restore(work, kernels):
    src = project(work)
    config = work/'antt-project.json'
    mounts = json.loads(config.read_text())
    mounts['mounts']['RattleTrees'] = str(ROOT/'logic/semantics/trees')
    config.write_text(json.dumps(mounts))
    with (src/'Lib.antt').open('a') as lib:
        for module in ('Restore', 'Pin', 'Save', 'Tag', 'Cancel', 'Order', 'Guard'):
            lib.write(f'pub mod {module}\n')
            file = f'{module}.antt'
            (src/file).write_text((HERE/file).read_text())
    pin = src/'Pin.antt'
    save = src/'Save.antt'
    tag = src/'Tag.antt'
    cancel = src/'Cancel.antt'
    guard = src/'Guard.antt'
    proof = src/'Restore.antt'
    cache = work/'cache'
    env = dict(os.environ, ANTT_CACHE_DIR=str(cache))
    cmd = [os.environ.get('ANTT', ROOT/'build/antt'), 'check', '-j', '1', src]
    subprocess.run(cmd, env=env, check=True)
    if kernels:
        checker = os.environ.get('ANTT_CORE', ROOT/'build/cargo/release/antt-core')
        goals = ['Rattle.Restore.locate', 'Rattle.Restore.load_from', 'Rattle.Restore.restore',
                 'Rattle.Restore.resume', 'Rattle.Restore.initial', 'Rattle.Pin.resolve',
                 'Rattle.Pin.stable', 'Rattle.Pin.pinned', 'Rattle.Pin.across',
                 'Rattle.Save.send', 'Rattle.Save.readable', 'Rattle.Save.save', 'Rattle.Save.roundtrip',
                 'Rattle.Tag.encode', 'Rattle.Tag.decode', 'Rattle.Tag.publish', 'Rattle.Tag.inspect',
                 'Rattle.Tag.route', 'Rattle.Tag.complete', 'Rattle.Tag.consumed', 'Rattle.Tag.pending',
                 'Rattle.Cancel.select', 'Rattle.Cancel.drop', 'Rattle.Guard.retained',
                 'Rattle.Guard.agrees', 'Rattle.Guard.split', 'Rattle.Guard.execute']
        output = subprocess.check_output(
            [checker, '--kernel', 'both', '--hashes', '--allow-native-ext', 'nat,char,string',
             *(arg for goal in goals for arg in ('--show', goal)), cache], text=True)
        rows = output.splitlines()
        names = [line.split('"')[1] for line in rows if line.startswith('-- content hash of the statement of ')]
        if (not {'kernel: new', 'kernel: proved', 'passed'} <= set(rows) or names != goals
                or sum(s.endswith('; axioms: none') for s in rows) != len(goals)):
            raise ValueError('incomplete restore kernel evidence')
        for line in rows:
            if line.startswith(('kernel:', 'checked:', '-- content hash of the statement of ',
                                '-- it rests on ', 'passed')):
                print(line)
    mutations = [
        (guard, '→ R.member x (C.with_flags lang c kept)\n  retained', '→ R.member x kept\n  retained', 'retained'),
        (guard, 'L.set_flags lang c.function k 0', 'L.set_flags lang c.function k 1', 'split'),
        (guard, 'cond (O.decision lang c bits place)', 'cond true', 'execute'),
        (cancel, 'get_elem? sites state ≡ some pair\n        → T.TagAt',
         'get_elem? sites 0 ≡ some pair\n        → T.TagAt', 'drop'),
        (cancel, 'R.advance mem (suc n) (run_body', 'R.advance mem n (run_body', 'drop'),
        (cancel, 'R.has lang c ctx types mem base expected final y',
         'R.has lang c ctx types mem base expected env y', 'drop'),
        (tag, 'put before p 4 (layout ctx).align (bytes ctx state)',
         'put before p 4 (layout ctx).align (bytes ctx 0)', 'publish'),
        (tag, 'mem p 4 (layout ctx).align ≡ some (bytes ctx finished)',
         'mem p 4 (layout ctx).align ≡ some (bytes ctx 0)', 'consumed'),
        (tag, 'C.return_poll lang c 1 [ result ]) env', 'C.return_poll lang c 0 [ result ]) env', 'complete'),
        (tag, 'S.drain put (suc count) before', 'S.drain put count before', 'pending'),
        (save, "run.0 (local x) ≡ env (local x)", "run.0 (local x) ≡ env (local 0)", "roundtrip"),
        (save, 'put mem p size align bytes', 'put mem p size 1 bytes', 'emit'),
        (save, 'final p layout.size layout.align ≡ after', 'final p layout.size layout.align ≡ before', 'access'),
        (save, 'M.copy source)) ]', 'M.copy cursor)) ]', 'start'),
        (save, '→ saved (C.with_flags lang c kept) before binding.0 rest env',
         '→ saved kept before binding.0 rest env', 'save'),
        (pin, 'some (offset_by base item.offset)', 'some (offset_by base 0)', 'resolve'),
        (pin, 'right.0 (C.local_of lang c x)', 'right.0 (C.local_of lang c 0)', 'across'),
    ]
    mutations.extend((proof, original, mutation, goal) for original, mutation, goal in [
        ('offset_by base field.offset ≡ p', 'offset_by base 0 ≡ p', 'locate'),
        ('mem p layout.size layout.align ≡ some bytes\n    pub decoded',
         'mem p layout.size 1 ≡ some bytes\n    pub decoded', 'load_from'),
        ('target ≔ M.load (M.deref (M.copy cursor) ty)',
         'target ≔ M.load (M.deref (M.copy 0) ty)', 'unit'),
        ('→ restored (C.with_flags lang c kept) loads env', '→ restored kept loads env', 'restore'),
        ('(loads +++ body) env) body', '(loads +++ body) env) M.skip', 'resume'),
        ('(D.switch_of m.poll.body) 0 env', '(D.switch_of m.poll.body) 1 env', 'initial'),
    ])
    for proof, original, mutation, goal in mutations:
        text = proof.read_text()
        if text.count(original) != 1:
            raise ValueError('stale restore mutation')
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
        check_restore(Path(directory), options.kernels)
