#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check the drive and run quotations against the program returned by the partial.rt verdict."""
import argparse
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from exercise import HEADERS, HERE, ROOT, SOURCE, collect, modules, render, verdict
from planner import build, callers
from placement import kernels


def boot_modules(src):
    with (src / 'Lib.antt').open('a') as lib:
        for folder, names in (
            (HERE.parents[1] / 'source', 'Replay Return Callback Install'),
            (HERE.parent, 'Save Restore'),
            (HERE.parent / 'poll', 'Call FrameWorld Eligible'),
            (HERE, 'Methods Prefix Slice Driver First Allocate Caller Reach Task Handoff Waker'),
        ):
            for name in names.split():
                text = (folder / f'{name}.antt').read_text().replace('Rattle.', 'TreeBudget.')
                (src / f'{name}.antt').write_text(text)
                lib.write(f'pub mod {name}\n')
    proof = (HERE / 'Boot.antt').read_text()
    (src / 'Coverage.antt').write_text(proof)
    goals = re.findall(r'^pub (\w+) :', proof, re.M)
    if not {'start', 'launch', 'entered', 'handed', 'initialized', 'stored_owner'} <= set(goals):
        raise ValueError('incomplete boot proof')
    return goals


def check(work, stdlib, replay, boot=False):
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

    goals = boot_modules(src) if boot else ('run', 'drive', 'exchange', 'noop', 'from_waker', 'poll')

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
        kernels(work, goals=(), coverage_goals=goals)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kernels', action='store_true')
    parser.add_argument('--stdlib', type=Path, help='flat bootstrap standard library interfaces and exports')
    parser.add_argument('--boot', action='store_true', help='check a concrete machine entry from initialized statics')
    options = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp), options.stdlib, options.kernels, options.boot)
