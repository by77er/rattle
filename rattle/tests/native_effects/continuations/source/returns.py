#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Replay Ok(42) through the wrapper and handler client, up to exit status zero."""
import argparse
from pathlib import Path
import tempfile

import install
from install import MAIN, WRAPPER
from parse import kernels, mutations
from stack import HERE, elaborate


def prepare(root):
    install.prepare(root)
    src = root / 'src'
    with (src / 'Lib.antt').open('a') as lib:
        lib.write('pub mod Return\n')
    (src / 'Return.antt').write_text((HERE / 'Return.antt').read_text())
    (src / 'Proof.antt').write_text(f'''from Rattle.body.specs.Lowering use lower_function
use Rattle.Source as S
use Rattle.Return as R
use RattleLanguage.Syntax as M
from std.Option use Option
from std.Path use refl

abbrev main : Option M.Function
main = lower_function S.lang_{MAIN} S.typed_{MAIN}
abbrev wrapper : Option M.Function
wrapper = lower_function S.lang_{WRAPPER} S.typed_{WRAPPER}

pub exact : R.main_shape main × R.wrapper_shape wrapper
exact = ((refl, refl, refl, refl), (refl, refl, refl, refl))

pub client : R.main_returns main
client = R.main_verified main exact.0

pub entry : R.wrapper_returns wrapper
entry = R.wrapper_verified wrapper exact.1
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
            kernels(root, ['Rattle.Return.' + name for name in
                           ('resumed', 'wrapper_body', 'wrapper_verified', 'main_verified')] +
                    ['Rattle.Proof.exact', 'Rattle.Proof.client', 'Rattle.Proof.entry'])
        if args.mutations:
            mutations(root, [
                ('wrong wrapper value', 'S.move 3) ∷ []', 'S.move 7) ∷ []'),
                ('wrong comparison', 'S.constant 0 42', 'S.constant 0 41'),
                ('wrong success exit', 'S.constant 11 0', 'S.constant 11 1')])
