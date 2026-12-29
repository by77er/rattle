#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check the drive and run quotations against the program returned by the partial.rt verdict."""
import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import tempfile

from exercise import HEADERS, HERE, ROOT, SOURCE, collect, modules, render, verdict
from planner import build, callers
from placement import kernels


def check(work, stdlib, replay):
    reader = build(work, stdlib)
    ordinary = callers(reader, work)
    quote = 'use Rattle.body.specs.Lowering as L\n' + render(collect(SOURCE)) + ordinary
    src = modules(work, quote, proof=None)
    # This verdict has its own lookup claims in place of the generic
    # per-coroutine coverage suite used by exercise.py.
    shutil.copyfile(HERE / 'Methods.antt', src / 'Coverage.antt')
    shutil.copyfile(HERE / 'Helpers.antt', src / 'Helpers.antt')
    with (src / 'Lib.antt').open('a') as lib:
        lib.write('pub mod Helpers\n')

    logic = (ROOT / 'compiler/cli/requests/tests/logic.args').read_text().splitlines()
    subprocess.run(['build/effects', 'theorem', *HEADERS, '--untracked', *logic,
                    '--contracts', 'bazel-bin/library/core/core.contracts',
                    '--antt', 'Lib.antt=effects/proofs/Lib.antt',
                    '--output', work / 'app.theorem', SOURCE], cwd=ROOT, check=True)
    result = verdict(work, src, 'checked')
    if result.returncode or not (work / 'checked.cache/TreeBudget.Coverage.oantt').is_file():
        raise ValueError('caller lookup failed\n' + result.stdout[:2500])
    subprocess.run([work / 'checked'], check=True, timeout=10)
    for file in [reader, src / 'Source.antt', work / 'app.theorem', work / 'checked']:
        print(hashlib.sha256(file.read_bytes()).hexdigest(), file.name)
    print('PASS caller lookup and all eight completion/cancellation traces')
    if replay:
        kernels(work, goals=(), coverage_goals=('run', 'drive', 'exchange', 'noop', 'from_waker', 'poll'))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kernels', action='store_true')
    parser.add_argument('--stdlib', type=Path, help='flat bootstrap standard library interfaces and exports')
    options = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp), options.stdlib, options.kernels)
