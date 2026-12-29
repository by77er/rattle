#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check drop order against explicit live inventories for partial.rt."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

from check import HERE, ROOT, project
from quote.render import collect, render, bodies


def fixture():
    facts = collect(HERE/'ownership/partial.rt')
    release, exchange = bodies(facts)
    child = release['frame'][0][0]
    parent = exchange['frame'][0][0]
    # These expectations are independent of the generated drop statements.
    # A change in local numbering requires reviewing the fixture again.
    code = """from Prim.Native.Nat use ℕ
from std.List use List
from std.Bool use Bool
use Rattle.Order as O
""" + render(facts)
    goals = []
    for name, creator, witness in [('child', child, 6), ('parent', parent, 10)]:
        code += f"""
pub start_{name} : O.initial typed_{creator}.on_cancel ≡ some (S.variable 0, {witness})
start_{name} = refl
"""
        goals.append('start_' + name)
    cases = [('child', child, 0, False, ['(S.variable 2, 6)'])]
    for index, local in enumerate([12, 19]):
        for full in (False, True):
            extra = ['(S.variable 6, 9)'] if full else []
            cases.append((f'parent_{index}_{int(full)}', parent, index, full,
                          [f'(S.variable {local}, 8)', *extra, '(S.field (S.variable 3) 1 2, 9)']))
    for name, creator, index, full, due in cases:
        # Only extra has a flag. The earlier and later calls are unguarded.
        bits = '[ (λ _. false) ]' if name == 'child' else (
            '[ (λ _. false), (λ _. ' + str(full).lower() + '), (λ _. false) ]')
        code += f"""
abbrev bits_{name} : List (ℕ → Bool)
bits_{name} = {bits}
abbrev due_{name} : List O.Item
due_{name} = [ {', '.join(due)} ]
pub order_{name} : O.right lang_{creator} typed_{creator} {index} bits_{name} due_{name}
order_{name} = O.exact lang_{creator} typed_{creator} {index} bits_{name} due_{name} refl refl
"""
        goals.append('order_' + name)
    return code, goals


def check(work, kernels):
    src = project(work)
    config = work/'antt-project.json'
    data = json.loads(config.read_text())
    data['mounts']['RattleTrees'] = str(ROOT/'logic/semantics/trees')
    config.write_text(json.dumps(data))
    with (src/'Lib.antt').open('a') as lib:
        for name in ('Restore', 'Order'):
            lib.write(f'pub mod {name}\n')
            (src/f'{name}.antt').write_text((HERE/f'{name}.antt').read_text())
        lib.write('pub mod Inventory\n')
    proof = src/'Inventory.antt'
    text, instances = fixture()
    proof.write_text(text)
    cache = work/'cache'
    env = dict(os.environ, ANTT_CACHE_DIR=str(cache))
    cmd = [os.environ.get('ANTT', ROOT/'build/antt'), 'check', '-j', '1', src]
    subprocess.run(cmd, env=env, check=True)
    if kernels:
        checker = os.environ.get('ANTT_CORE', ROOT/'build/cargo/release/antt-core')
        goals = ['Rattle.Order.' + x for x in ('unique', 'executes', 'exact')]
        goals.extend('Rattle.Inventory.' + x for x in instances)
        output = subprocess.check_output(
            [checker, '--kernel', 'both', '--hashes', '--allow-native-ext', 'nat,char,string',
             *(arg for goal in goals for arg in ('--show', goal)), cache], text=True)
        rows = output.splitlines()
        names = [line.split('"')[1] for line in rows if line.startswith('-- content hash of the statement of ')]
        if (names != goals or not {'kernel: new', 'kernel: proved', 'passed'} <= set(rows)
                or sum(s.endswith('; axioms: none') for s in rows) != len(goals)):
            raise ValueError('incomplete order evidence')
        print(output)
    original = '(S.variable 12, 8), (S.variable 6, 9), (S.field (S.variable 3) 1 2, 9)'
    if text.count(original) != 1:
        raise ValueError('stale drop plan')
    child, extra, tail = original[1:-1].split('), (')
    for name, changed in [('reorder', (extra, child, tail)), ('omit', (child, tail)),
                          ('repeat', (child, extra, extra, tail)),
                          ('moved', (child, extra, tail.replace('1 2', '0 2')))]:
        replacement = '(' + '), ('.join(changed) + ')'
        proof.write_text(text.replace(original, replacement))
        result = subprocess.run(cmd, env=env, capture_output=True, text=True)
        log = result.stderr + result.stdout
        if result.returncode != 1 or not any(
                'Inventory.antt:' in line and 'in `order_parent_0_1`' in line and 'TypeMismatch:' in line
                for line in log.splitlines()):
            raise ValueError('unexpected mutation result\n' + log[-1200:])
        print('PASS rejected mutation ' + name)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kernels', action='store_true')
    opts = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        check(Path(directory), opts.kernels)
