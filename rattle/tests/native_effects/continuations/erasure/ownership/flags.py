#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check flag selection and execution against the compiler and MIR denotation."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

from exercise import HERE, ROOT, SOURCE, bodies, collect, render
from check import project


def fixture(facts):
    # Recompute flag lists from the actual suspension sites in the typed body.
    code = """from Prim.Native.Nat use ℕ
from std.List use List, map
use Rattle.body.specs.Checking as K
use Rattle.body.specs.Lowering as L
use Rattle.Flags as F
""" + render(facts)
    goals = []
    child, parent = bodies(facts)
    if child['flag']:
        raise ValueError('expected no flags in release')
    for rows in (child, parent):
        n = rows['frame'][0][0]
        code += f"""
pub whole_{n} : K.is_well_formed_coroutine lang_{n} typed_{n} ≡ true
whole_{n} = refl
"""
        goals.append('whole_' + n)
    [(flag,)] = parent['flag']
    _, kind, variable = parent['place'][int(flag)]
    if kind != 'variable' or parent['var'][int(variable)][-1] != '"extra"':
        raise ValueError('expected a single flag on extra')
    x = len(parent['var'])
    code += f"""
abbrev task : S.Coroutine
task = typed_{n}
abbrev lang : LangItems
lang = lang_{n}

pub preserved :
    map (λ (site : List ℕ × S.Body). L.flags_of lang task.function (C.shifted lang task) site.0)
      (C.awaits (S.statements task.function.body)) ≡ [ [ {x} ], [ {x} ] ]
preserved = refl

pub extra : (body : M.Body)
    → L.if_full lang task.function (C.convention lang task) (S.variable {variable}) body ≡
      some (L.single (M.Statement.cond (M.copy (C.local_of lang task {x})) body M.skip))
extra body = F.row_guard lang task.function (C.convention lang task)
    [] (S.variable {variable}) [] body refl refl
"""
    return code, [*goals, 'preserved', 'extra']


def check(work, kernels):
    src = project(work)
    config = work / 'antt-project.json'
    mounts = json.loads(config.read_text())
    mounts['mounts']['RattleTrees'] = str(ROOT / 'logic/semantics/trees')
    config.write_text(json.dumps(mounts))
    with (src / 'Lib.antt').open('a') as lib:
        lib.write('pub mod Flags\npub mod Fixture\n')
    proof = src / 'Flags.antt'
    text = (HERE / 'Flags.antt').read_text()
    proof.write_text(text)
    case, concrete = fixture(collect(SOURCE))
    (src / 'Fixture.antt').write_text(case)
    cache = work / 'cache'
    env = dict(os.environ, ANTT_CACHE_DIR=str(cache))
    cmd = [os.environ.get('ANTT', ROOT / 'build/antt'), 'check', '-j', '1', src]
    subprocess.run(cmd, env=env, check=True)
    if kernels:
        checker = os.environ.get('ANTT_CORE', ROOT / 'build/cargo/release/antt-core')
        goals = ['Rattle.Flags.' + name for name in ('selects', 'row_guard', 'kept', 'partial', 'execute')]
        goals += ['Rattle.Fixture.' + name for name in concrete]
        output = subprocess.check_output(
            [checker, '--kernel', 'both', '--hashes', '--allow-native-ext', 'nat,char,string',
             *(arg for goal in goals for arg in ('--show', goal)), cache], text=True)
        rows = output.splitlines()
        names = [line.split('"')[1] for line in rows if line.startswith('-- content hash of the statement of ')]
        if (not {'kernel: new', 'kernel: proved', 'passed'} <= set(rows) or names != goals
                or sum(s.endswith('; axioms: none') for s in rows) != len(goals)):
            raise ValueError('incomplete flag kernel evidence')
        for line in rows:
            if line.startswith(('kernel:', 'checked:', '-- content hash of the statement of ',
                                '-- it rests on ', 'passed')):
                print(line)
    for before, after, theorem in [
        ('(L.flags lang f k test) ≡ test p', '(L.flags lang f k test) ≡ false', 'selects'),
        ('≡ any (eqb (root_of p)) xs', '≡ false', 'kept'),
        ('i a)))) ≡ false', 'i a)))) ≡ true', 'partial'),
        ('(slot (length f.variables) pre)) ≡ some (bool b)',
         '(slot (length f.variables) pre)) ≡ some (bool (not b))', 'execute'),
    ]:
        if text.count(before) != 1:
            raise ValueError(f'stale mutation for {theorem}')
        proof.write_text(text.replace(before, after))
        result = subprocess.run(cmd, env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True)
        proof.write_text(text)
        if result.returncode != 1 or not any(
                'Flags.antt:' in line and f'in `{theorem}`' in line and 'TypeMismatch:' in line
                for line in result.stdout.splitlines()):
            raise ValueError('unexpected mutation result\n' + result.stdout[-3000:])
        print(f'PASS rejected mutation in {theorem}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kernels', action='store_true')
    options = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        check(Path(directory), options.kernels)
