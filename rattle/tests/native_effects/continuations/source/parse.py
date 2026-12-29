#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Replay both reply paths of input::parse on its quoted lowering."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from stack import HERE, ROOT, LocalProgram, elaborate, need

sys.path.insert(0, str(HERE.parent / 'erasure'))
from check import project
from quote import render

PARSER = '8108154784680491596'


def unit(root, key):
    original = (HERE.parent.parent / 'resumable/input.rt').read_bytes().decode()
    path = root / 'input.rt'
    path.write_bytes(LocalProgram(original, 'input').emit().encode())
    raw = render.collect(path, crate='input', stack=True)
    group, = [g for g in render.bodies(raw, header='stack') if g['stack'][0][0] == key]
    return quoted(root, [group])


def quoted(root, groups):
    quote = render.PRELUDE + 'use Rattle.body.specs.Lowering as L\n' + ''.join(map(render.quote, groups))
    src = project(root)
    config = root / 'antt-project.json'
    settings = json.loads(config.read_text())
    settings['mounts'].update(RattleTrees=str(ROOT / 'logic/semantics/trees'),
                              RattleIntegers=str(ROOT / 'logic/semantics/integers'))
    config.write_text(json.dumps(settings))
    with (src / 'Lib.antt').open('a') as lib:
        lib.write('pub mod Source\npub mod Call\npub mod Proof\n')
    (src / 'Source.antt').write_text(quote)
    (src / 'Call.antt').write_text((HERE.parent / 'erasure/poll/Call.antt').read_text())
    return src


def prepare(root):
    src = unit(root, PARSER)
    with (src / 'Lib.antt').open('a') as lib:
        lib.write('pub mod Parse\n')
    (src / 'Parse.antt').write_text((HERE / 'Parse.antt').read_text())
    (src / 'Proof.antt').write_text(f'''from Rattle.body.specs.Lowering use lower_function
use Rattle.Source as S
use Rattle.Parse as P
from std.Path use refl

pub exact : P.shaped (lower_function S.lang_{PARSER} S.typed_{PARSER})
exact = (refl, refl, refl)

pub parse : P.parses (lower_function S.lang_{PARSER} S.typed_{PARSER})
parse = P.verified (lower_function S.lang_{PARSER} S.typed_{PARSER}) exact
''')


def kernels(root, names=None):
    checker = os.environ.get('ANTT_CORE', ROOT / 'build/cargo/release/antt-core')
    names = names or ['Rattle.Parse.calls_read', 'Rattle.Parse.success', 'Rattle.Parse.refusal',
             'Rattle.Parse.verified', 'Rattle.Proof.exact', 'Rattle.Proof.parse']
    selected = [word for name in names for word in ('--show', name)]
    result = subprocess.run([checker, '--kernel', 'both', '--hashes', '--allow-native-ext',
                             'nat,char,string', *selected, root / 'cache'], check=True,
                            capture_output=True, text=True)
    lines = result.stdout.splitlines()
    need({'kernel: new', 'kernel: proved', 'passed'} <= set(lines)
         and sum(s.endswith('axioms: none') for s in lines) == len(names)
         and not re.search('not checked: [1-9]', result.stdout), 'incomplete kernel pass')
    for line in lines:
        if line.startswith(('kernel:', 'checked:', '-- content hash of the statement of ',
                            '-- it rests on ', 'passed')):
            print(line)


def mutations(root, changes=None):
    source = root / 'src/Source.antt'
    original = source.read_text()
    for label, before, after in changes or [
            ('wrong reader', 'S.function 635746833194287437', 'S.function 635746833194287438'),
            ('increment by two', 'S.constant 5 1', 'S.constant 5 2'),
            ('subtraction', 'M.add M.strict', 'M.sub M.strict'),
            ('success returns Err', 'S.assign 1 (S.construct 0', 'S.assign 1 (S.construct 1'),
            ('cancellation returns Ok', 'S.assign 9 (S.construct 1', 'S.assign 9 (S.construct 0')]:
        need(original.count(before) == 1, 'stale mutation ' + label)
        source.write_text(original.replace(before, after))
        result = elaborate(root, capture_output=True, text=True)
        log = result.stdout + result.stderr
        need(result.returncode and 'TypeMismatch: in `exact`' in log,
             f'expected a different MIR body for {label}\n{log[:1200]}')
        print('rejected', label)
    source.write_text(original)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kernels', action='store_true')
    parser.add_argument('--mutations', action='store_true')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        prepare(root)
        elaborate(root, check=True)
        if args.kernels:
            kernels(root)
        if args.mutations:
            mutations(root)
