#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check the stores that install the handler and the call into input::parse."""
import argparse
from pathlib import Path
import tempfile

from callback import selected_units
from parse import kernels, mutations
from stack import HERE, elaborate

MAIN = '12930405624297993497'
WRAPPER = '14704648383345694918'


def prepare(root):
    src = selected_units(root, [MAIN, WRAPPER])
    with (src / 'Lib.antt').open('a') as lib:
        lib.write('pub mod Install\n')
    (src / 'Install.antt').write_text((HERE / 'Install.antt').read_text())
    (src / 'Proof.antt').write_text(f'''from Rattle.body.specs.Lowering use lower_function
use Rattle.Source as S
use Rattle.Install as I
use RattleLanguage.Syntax as M
from std.Option use Option
from std.Path use refl

abbrev main : Option M.Function
main = lower_function S.lang_{MAIN} S.typed_{MAIN}
abbrev wrapper : Option M.Function
wrapper = lower_function S.lang_{WRAPPER} S.typed_{WRAPPER}

pub exact : I.shaped main × I.wrapper_shape wrapper
exact = ((refl, refl, refl), (refl, refl, refl))

pub installation : I.starts main
installation = I.verified main exact.0

pub entry : I.enters wrapper
entry = I.wrapper_verified wrapper exact.1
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
            kernels(root, ['Rattle.Install.' + name for name in
                           ('encode', 'supplies_memory', 'builds', 'reads_capture', 'verified',
                            'wrapper_verified')] + ['Rattle.Proof.exact', 'Rattle.Proof.installation',
                                                   'Rattle.Proof.entry'])
        if args.mutations:
            mutations(root, [
                ('wrong stored arm', 'S.write (S.variable 4) (S.move 7)', 'S.write (S.variable 4) (S.move 9)'),
                ('wrong action reference', 'S.borrow T.unique (S.variable 5)', 'S.borrow T.unique (S.variable 4)'),
                ('wrong closure field', 'S.construct 0 ((S.move 11)', 'S.construct 0 ((S.move 8)'),
                ('wrong wrapper receiver', 'S.move 12) ∷ (S.constant 2 0)', 'S.move 8) ∷ (S.constant 2 0)'),
                ('wrong capture load', 'S.variable 0) 4) 0 3) 6)', 'S.variable 0) 4) 1 3) 6)'),
                ('wrong parser receiver', 'S.move 5) ∷ []', 'S.move 3) ∷ []')])
