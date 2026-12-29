#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Replay compiler storage and numbering on ordinary typed stack records."""
import argparse
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'erasure/quote'))
import lang_link
import render
import stored
from storage_link import prepare, storage_command, check_kernels

IMPORTS = '''from Rattle.base.specs.Item use child_id
from Rattle.typed_link.specs.Lowers use typed, lowering, lowering_with
from Rattle.body.specs.Lowering use lower_function
from RattleLanguage.Options use any
from std.Bool use ◌&&◌
'''


def statement(group):
    key = group['stack'][0][0]
    raw, _ = lang_link.metadata(group)
    return raw + f'''
pub lowered_{key} : lowering known_{key} function_{key} ≡ lower_function Q.lang_{key} Q.typed_{key}
unfolding lowering_with listing reads visit number shows is_marker term_of node_at body_at place_of function_{key} child_id
lowered_{key} = refl
'''


def quotation(groups):
    return ('from Prim.Native.String use String\n'
            'from RattleLemmas.Text use text_of, codes\n'
            + render.PRELUDE + 'use Rattle.body.specs.Lowering as L\n'
            + ''.join(render.quote(group, decoder=True) for group in groups))


def check(work, headers, groups, kernels=False, *, quote=None):
    prepare(work)
    (work/'Build.antt').write_text((render.ROOT/'compiler/lower/tests/statement/specs/Build.antt').read_text())
    (work/'Quoted.antt').write_text(quote if quote is not None else quotation(groups))
    (work/'Raw.antt').write_text(stored.IMPORTS + IMPORTS + ''.join(map(statement, groups)))
    with (work/'Lib.antt').open('a') as lib:
        lib.write('pub mod Build\npub mod Quoted\npub mod Raw\n')
    subprocess.run(storage_command(work, headers), cwd=render.ROOT, check=True)
    if not (work/'link.contracts.cache/Rattle-typed_link-specs.Raw.oantt').is_file():
        raise ValueError('missing ordinary lowering check')
    if kernels:
        check_kernels(work, ['Rattle-typed_link-specs.Raw.'+name+'_'+group['stack'][0][0]
                             for group in groups for name in ('link', 'lowered')])
    print(f'PASS compiler storage and lowering for {len(groups)} ordinary bodies')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('--dep', action='append', type=Path, default=[])
    parser.add_argument('--headers', type=Path)
    parser.add_argument('--kernels', action='store_true')
    args = parser.parse_args()
    text = render.collect(args.source, stack=True, dependencies=args.dep)
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp), args.headers, render.bodies(text, header='stack'), args.kernels)
