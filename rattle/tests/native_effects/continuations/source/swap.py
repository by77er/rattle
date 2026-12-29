#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Replay concrete counter syntax and receiver derivations, independently of native linking."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from check import HERE, ROOT, lower, need
from counter_link import Audit, witness


def propose(source):
    program = lower.Program(source)
    code = program.emit()
    audit = Audit()
    audit.check('app', source, code, program.summary())
    return witness(source, code, audit.edges).replace('TreeBudget.', 'direct.')


def check(root, kernels, mutations):
    src = root / 'src'
    src.mkdir()
    mounts = dict(std=str(ROOT / 'antt/lib'), native=str(ROOT / 'antt/lib/native'),
                  text=str(ROOT / 'antt/lib/native-text'), effects=str(HERE.parents[1] / 'semantics'))
    (root / 'antt-project.json').write_text(json.dumps({
        'name': 'direct', 'mounts': mounts, 'native-extensions': ['nat', 'char', 'string']}))
    for name in ('Grammar', 'Swap', 'SwapText'):
        shutil.copyfile(HERE / (name + '.antt'), src / (name + '.antt'))
    (src / 'Lib.antt').write_text('pub mod Grammar\npub mod Swap\npub mod SwapText\npub mod Normal\npub mod High\n')
    for name, path in [('Normal', HERE.parents[1] / 'scoped/forward.rt'), ('High', HERE / 'saturated/forward.rt')]:
        (src / (name + '.antt')).write_text(propose(path.read_bytes().decode('ascii')))
    cache = root / 'cache'
    cmd = [os.environ.get('ANTT', ROOT / 'build/antt'), 'check', '-j', '1', src]
    env = dict(os.environ, ANTT_CACHE_DIR=str(cache))
    subprocess.run(cmd, check=True, env=env)
    if kernels:
        names = ['effects.Routes.agreement', 'direct.Swap.arguments', 'direct.Swap.preserves']
        names += [f'direct.{name}.{key}' for name in ('Normal', 'High') for key in ('installed', 'syntax')]
        checker = os.environ.get('ANTT_CORE', ROOT / 'build/cargo/release/antt-core')
        out = subprocess.check_output([checker, '--kernel', 'both', '--hashes', '--allow-native-ext',
                                       'nat,char,string', *[v for n in names for v in ('--show', n)], cache],
                                      text=True)
        lines = out.splitlines()
        need({'kernel: new', 'kernel: proved', 'passed'} <= set(lines)
             and sum(s.endswith('axioms: none') for s in lines) == len(names)
             and not re.search('not checked: [1-9]', out), 'incomplete kernel pass')
        for line in lines:
            if line.startswith(('kernel:', 'checked:', '-- content hash of the statement of ', '-- it rests on ', 'passed')):
                print(line)
    if mutations:
        target = src / 'High.antt'
        proof = target.read_text()
        for old, new in [
                ('Left => forward Right', 'Left => forward Left'),
                ('pair(rattle_scope_arg1, rattle_scope_arg0)', 'pair(rattle_scope_arg0, rattle_scope_arg1)'),
                ('perform Right.advance(2)', 'perform Right.advance(3)'),
                ('(255, 255)', '(255, 254)'),
                ('Counter::advance(rattle_scope_arg0, 3)', 'Counter::advance(rattle_scope_arg0, 2)'),
                ('saturating_add', 'wrapping_add'),
                ('if relayed != 255', 'if relayed != 254'),
                ('(0, outer 1)', '(0, outer 0)')]:
            need(old in proof, 'missing mutation target ' + old)
            target.write_text(proof.replace(old, new, 1))
            result = subprocess.run(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            need(result.returncode and re.search(r'High.antt:\d+:\d+: TypeMismatch: in `(syntax|checked)`',
                                                 result.stdout), 'unexpected mutation result ' + new + result.stdout[-850:])
            print('rejected', new)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kernels', action='store_true')
    parser.add_argument('--mutations', action='store_true')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp), args.kernels, args.mutations)
