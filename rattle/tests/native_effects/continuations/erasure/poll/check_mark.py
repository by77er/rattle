#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check the marked destructor and its helpers in a partial.rt application verdict."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from placement import ROOT, modules, verdict, kernels
from quote.render import PRELUDE, bodies, collect, quote, render

SOURCE = HERE.parent/'ownership/partial.rt'
LOWERING = 'use Rattle.body.specs.Lowering as L\n'


def mark():
    [body] = [g for g in bodies(collect(SOURCE, stack=True), header='stack')
              if g['stack'][0][0] == '521110214662392824']
    return quote(body)


def quotation():
    return LOWERING + PRELUDE + mark()


def check(work, theorem, replay):
    src = modules(work, LOWERING + render(collect(SOURCE)) + mark(), proof=None)
    shutil.copyfile(HERE/'MarkLookup.antt', src/'Coverage.antt')
    shutil.copyfile(HERE/'Operations.antt', src/'Operations.antt')
    with (src/'Lib.antt').open('a') as lib:
        lib.write('pub mod Operations\n')
    if not theorem:
        theorem = work/'app.theorem'
        logic = (ROOT/'compiler/cli/requests/tests/logic.args').read_text().splitlines()
        subprocess.run(['build/effects', 'theorem', '--threads', '1', '--crate-name', 'app',
                        '--library-crates', 'core', '--interface', 'bazel-bin/library/core/core.rti',
                        '--codegen-interface', 'bazel-bin/library/core/core.rtc', '--untracked', *logic,
                        '--contracts', 'bazel-bin/library/core/core.contracts',
                        '--antt', 'Lib.antt=effects/proofs/Lib.antt', '--output', theorem, SOURCE],
                       cwd=ROOT, check=True)
    result = verdict(work, src, 'checked', [theorem])
    if result.returncode or not (work/'checked.cache/TreeBudget.Coverage.oantt').is_file():
        raise ValueError('destructor lookup failed\n' + result.stdout[:2500])
    subprocess.run([work/'checked'], check=True, timeout=10)
    print('PASS linked destructor and helper lookups, eight traces')
    if replay:
        kernels(work, goals=(), caches=[Path(str(theorem)+'.cache')],
                coverage_goals=('linked_poll', 'linked_mark', 'called', 'get', 'mul', 'add',
                                'replace', 'set', 'types', 'old_value', 'parent_body',
                                'child_body', 'child_mark', 'depth'))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('theorem', type=Path, nargs='?', help='reuse an app.theorem for partial.rt')
    parser.add_argument('--kernels', action='store_true')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        check(Path(directory), args.theorem, args.kernels)
