#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Exercise the reader independently of the linked method-table check."""
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/'source'))
from parse import unit, elaborate, kernels, mutations

READER = '635746833194287437'


def check(root):
    src = unit(root, READER)
    with (src/'Lib.antt').open('a') as lib:
        for name in ('Reply', 'Publication'):
            lib.write('pub mod '+name+'\n')
            (src/(name+'.antt')).write_text((HERE/(name+'.antt')).read_text())
    (src/'Proof.antt').write_text(f'''from Rattle.body.specs.Lowering use lower_function
from RattleLanguage.Types use Declarations
use Rattle.Source as S
use Rattle.Publication as P
from std.Path use refl

pub exact : P.shaped (lower_function S.lang_{READER} S.typed_{READER})
exact = refl

pub read : (d : Declarations) → P.installed d →
    P.publishes d (lower_function S.lang_{READER} S.typed_{READER})
read d lookup = P.verified d lookup (lower_function S.lang_{READER} S.typed_{READER}) exact
''')
    elaborate(root, check=True)
    kernels(root, ['Rattle.Reply.success', 'Rattle.Reply.refusal', 'Rattle.Publication.publication',
                   'Rattle.Publication.resolves', 'Rattle.Proof.exact', 'Rattle.Proof.read'])
    mutations(root, [
        ('wrong receiver', 'S.move 5', 'S.move 6'),
        ('wrong method', '3468323727838873945 0', '3468323727838873945 1'),
        ('reversed tuple', '(S.move 6) ∷ (S.copy 4)', '(S.copy 4) ∷ (S.move 6)'),
        ('wrong reply slot', 'S.call 3', 'S.call 2'),
        ('success returns Err', 'S.assign 1 (S.construct 0', 'S.assign 1 (S.construct 1'),
        ('cancellation returns Ok', 'S.assign 10 (S.construct 1', 'S.assign 10 (S.construct 0'),
    ])


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp))
