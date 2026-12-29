#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check the cross-crate reader, callback and parser on one fresh quotation."""
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/'source'))
from callback import KEYS
from parse import kernels, mutations, quoted
from receiver import interface, render
from stack import LocalProgram, elaborate

WRAPPER = '14704648383345694918'
PARSER = '8108154784680491596'
READER = '635746833194287437'


def entries(lookup):
    return ' '.join(f'({lookup(k)})' for k in (PARSER, READER, *KEYS))


def check(root):
    examples = HERE.parent.parent/'resumable'
    provider = LocalProgram((examples/'input.rt').read_text(), 'input')
    app = LocalProgram((examples/'handled.rt').read_text(), 'app', [provider.summary()])
    (root/'input.rt').write_text(provider.emit())
    (root/'app.rt').write_text(app.emit())
    inputs = render.collect(root/'input.rt', crate='input', stack=True)
    outputs = render.collect(root/'app.rt', stack=True, dependencies=[interface(root)])
    groups = render.bodies(inputs, header='stack') + render.bodies(outputs, header='stack')
    src = quoted(root, groups)
    with (src/'Lib.antt').open('a') as lib:
        for name in ('Callback', 'Parse', 'Reply', 'Publication', 'Boundary', 'Bindings', 'Walk'):
            folder = HERE.parent/'source' if name in ('Callback', 'Parse') else HERE
            (src/(name+'.antt')).write_bytes((folder/(name+'.antt')).read_bytes())
            lib.write(f'pub mod {name}\n')

    def lookup(k):
        return f'lower_function S.lang_{k} S.typed_{k}'

    args = entries(lookup)
    methods = ' '.join(f'({lookup(k)})' for k in KEYS)
    (src/'Proof.antt').write_text(f'''from Rattle.body.specs.Lowering use lower_function
from RattleLanguage.Types use Declarations
use Rattle.Source as S
use Rattle.Callback as C
use Rattle.Publication as P
use Rattle.Bindings as B
use Rattle.Walk as W
from std.Path use refl

pub exact : (d : Declarations) → B.matches d
    ({lookup(WRAPPER)}) ({lookup(PARSER)}) ({lookup(READER)})
exact d = (refl, refl, refl, refl)

pub bodies : (d : Declarations) → W.checks d {args}
bodies d = ((refl, refl, refl), (refl, refl, refl), tt, tt, tt)

pub walk : (d : Declarations) → P.installed d → W.success d {args}
walk d installed = W.verified d {args} (bodies d) installed
    (C.verified {methods} (refl, refl, refl))
''')
    elaborate(root, check=True)
    kernels(root, ['Rattle.Boundary.linked', 'Rattle.Bindings.connect', 'Rattle.Walk.finish',
                   'Rattle.Walk.verified', 'Rattle.Proof.exact', 'Rattle.Proof.bodies', 'Rattle.Proof.walk'])
    mutations(root, [
        ('wrong FnMut dictionary', 'T.impl 8444837019327567133', 'T.impl 8444837019327567134'),
        ('wrong drop dictionary', 'T.impl 3713296701635248778', 'T.impl 3713296701635248779'),
        ('reversed witnesses', 'terms = (1 ∷ 6 ∷ 7 ∷ 16 ∷ 8 ∷ [])',
         'terms = (1 ∷ 6 ∷ 8 ∷ 16 ∷ 7 ∷ [])'),
        ('wrong parser target', 'S.function 8108154784680491596', 'S.function 8108154784680491597'),
    ])


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as directory:
        check(Path(directory))
