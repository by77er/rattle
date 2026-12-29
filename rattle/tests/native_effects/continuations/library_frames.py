#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check real library MIR with and without the optional typed frame extraction."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT.parent/'docs/effect-design/evidence/composable'))
sys.path.insert(0, str(ROOT/'compiler/cli/scoped'))
sys.path.insert(0, str(ROOT/'compiler/cli/requests'))
import frame_binding
from lower import Program
import measure

# Package, input file, additional interfaces, (frames, suspension sites, loan origins).
# The stack client exercises opaque futures in dependent headers, even though
# neither the service crate nor its toy handler defines a coroutine itself.
CASES = [
    ('rattle_service', 'service/src/lib.rt', (), (0, 0, 0)),
    ('toy', 'examples/toy/src/lib.rt', ('rattle_service',), (0, 0, 0)),
    ('stack', 'examples/stack/src/main.rt', ('rattle_service', 'toy'), (1, 1, 1)),
    ('async_core', 'core/src/lib.rt', (), (0, 0, 0)),
    ('rattle_async', 'runtime/src/lib.rt', ('async_core',), (28, 34, 54)),
    ('async_kit', 'kit/src/lib.rt', ('async_core',), (11, 14, 32)),
    ('context', 'examples/context/src/main.rt', ('async_core', 'rattle_async'), (3, 3, 4)),
    ('echo', 'examples/echo/src/main.rt', ('async_core', 'rattle_async'), (2, 3, 11)),
    ('workload', 'workload.rt', ('async_core', 'rattle_async', 'async_kit', 'rattle_service'), (4, 7, 15)),
]


def prepare(repos, work):
    measure.snapshot(repos, work)
    for repo, paths in [('rattle-service', ['examples/toy', 'examples/stack']),
                        ('rattle-async', ['examples/context', 'examples/echo'])]:
        archive = subprocess.check_output(['git', '-C', repos/repo, 'archive', measure.PINS[repo], *paths])
        subprocess.run(['tar', '-xf', '-', '-C', work], input=archive, check=True)
    source = (HERE.parent/'workload/main.rt').read_text()
    (work/'workload.rt').write_text(Program(source, 'workload').emit())


def inspect(work, compiler, extractor, name, source, deps, expected):
    base = work/name
    inputs = measure.STD + [work/dep for dep in deps]
    args = [*measure.FLAGS, '--crate-name', name, *measure.interfaces(inputs)]
    if source.endswith('/lib.rt'):
        subprocess.run([compiler, 'interface', *args, '--output', base.with_suffix('.rti'),
                        '--codegen-output', base.with_suffix('.rtc'), work/source], cwd=ROOT, check=True)
    ordinary, audited, frames = (base.with_suffix(ext) for ext in ('.ir', '.checked.ir', '.frames'))
    for output, options in [(ordinary, []), (audited, ['--coroutines', frames])]:
        subprocess.run([extractor, *options, 'mir', *args, '--output', output, work/source],
                       cwd=ROOT, check=True)
    if not ordinary.stat().st_size or ordinary.read_bytes() != audited.read_bytes():
        raise ValueError(f'{name}: frame extraction changed the MIR projection')
    names = {int(key): path for tag, key, path in
             (line.split('\t') for line in ordinary.read_text().splitlines() if line.startswith('fn\t'))}
    plans = frame_binding.checked_frames(frame_binding.frames(frames.read_text()), names)
    counts = (len(plans), sum(len(p.sites) for p in plans.values()),
              sum(len(p.loan_origins) for p in plans.values()))
    if counts != expected:
        raise ValueError(f'{name}: expected frames, awaits, loans {expected}, found {counts}')
    print(f'{name}: identical MIR projection, {counts[0]} frames, {counts[1]} awaits, '
          f'{counts[2]} loan origins', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('repos', type=Path, help='parent of the two pinned library clones')
    parser.add_argument('--extractor', type=Path, default=ROOT/'bazel-bin/compiler/cli/requests/requests')
    parser.add_argument('--compiler', type=Path, default=os.environ.get('RATTLE', ROOT/'build/effects'))
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        prepare(args.repos, work)
        for case in CASES:
            inspect(work, args.compiler.absolute(), args.extractor.absolute(), *case)


if __name__ == '__main__':
    main()
