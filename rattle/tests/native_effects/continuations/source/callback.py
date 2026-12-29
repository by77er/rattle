#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Replay the actual three-function callback on input/handled."""
import argparse
from pathlib import Path
import tempfile

from parse import kernels, mutations, quoted
from receiver import interface, render
from stack import HERE, LocalProgram, elaborate

KEYS = ('210305414965559801', '347262102031846756', '10294421056709116343')


def selected_units(root, keys):
    examples = HERE.parent.parent / 'resumable'
    provider = LocalProgram((examples / 'input.rt').read_bytes().decode(), 'input')
    application = LocalProgram((examples / 'handled.rt').read_bytes().decode(), 'app', [provider.summary()])
    (root / 'input.rt').write_bytes(provider.emit().encode())
    (root / 'app.rt').write_bytes(application.emit().encode())
    raw = render.collect(root / 'app.rt', stack=True, dependencies=[interface(root)])
    groups = render.bodies(raw, header='stack')
    selected = []
    for key in keys:
        group, = [g for g in groups if g['stack'][0][0] == key]
        selected.append(group)
    src = quoted(root, selected)
    with (src / 'Lib.antt').open('a') as lib:
        lib.write('pub mod Callback\n')
    (src / 'Callback.antt').write_text((HERE / 'Callback.antt').read_text())
    return src


def prepare(root):
    src = selected_units(root, KEYS)
    functions = ' '.join(f'(lower_function S.lang_{k} S.typed_{k})' for k in KEYS)
    (src / 'Proof.antt').write_text(f'''from Rattle.body.specs.Lowering use lower_function
use Rattle.Source as S
use Rattle.Callback as C
from std.Path use refl

pub exact : C.shaped {functions}
exact = (refl, refl, refl)

pub callback : C.chain {functions}
callback = C.verified {functions} exact
''')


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
            kernels(root, ['Rattle.Callback.' + name for name in
                           ('decoded', 'sends', 'loads', 'calls_arm', 'constant', 'maps_result',
                            'forwards', 'complete', 'verified')] + ['Rattle.Proof.exact', 'Rattle.Proof.callback'])
        if args.mutations:
            mutations(root, [
                ('adapter changes operand', 'S.move 2) ∷ (S.move 1)', 'S.move 2) ∷ (S.move 2)'),
                ('wrong capture slot', 'S.variable 0) 8) 0 7)', 'S.variable 0) 8) 1 7)'),
                ('changed literal', 'S.constant 0 41', 'S.constant 0 40'),
                ('wrong arm result', 'S.assign 2 (S.construct 1', 'S.assign 2 (S.construct 0'),
                ('wrong action result', 'S.assign 3 (S.construct 0', 'S.assign 3 (S.construct 1')])
