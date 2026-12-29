#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check real library MIR with and without the optional typed frame extraction."""
import argparse
from hashlib import sha256
import json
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


def digest(path):
    with path.open('rb') as stream:
        h = sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
        return h.hexdigest()


def inspect(work, compiler, extractor, name, source, deps, expected, *, record=False):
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

    if record:
        # The request tool emits a projection. Hash the entire serialized MIR
        # from the compiler independently to catch instructions outside it.
        full = base.with_suffix('.mir')
        subprocess.run([compiler, 'mir', *args, '--output', full, work/source], cwd=ROOT, check=True)
        if not full.stat().st_size:
            raise ValueError(f'{name}: missing compiler MIR')
        return dict(mir=digest(full), projection=digest(ordinary), frames=digest(frames),
                    counts=list(counts))


def compare(before, after):
    for key in ('format', 'pins', 'interfaces', 'workload'):
        if before[key] != after[key]:
            raise ValueError(f'changed benchmark input: {key}')
    if before['crates'].keys() != after['crates'].keys():
        raise ValueError('changed crate set')
    for crate, evidence in after['crates'].items():
        for field, result in evidence.items():
            if before['crates'][crate].get(field) != result:
                raise ValueError(f'{crate}: changed {field}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('repos', type=Path, help='parent of the two pinned library clones')
    parser.add_argument('--extractor', type=Path, default=ROOT/'bazel-bin/compiler/cli/requests/requests')
    parser.add_argument('--compiler', type=Path, default=os.environ.get('RATTLE', ROOT/'build/effects'))
    parser.add_argument('--record', type=Path, help='write hashes of complete MIR, projections and frames')
    parser.add_argument('--baseline', type=Path, help='require equality with a prior --record file')
    args = parser.parse_args()
    recording = bool(args.record or args.baseline)
    compiler = Path(args.compiler).absolute()
    extractor = args.extractor.absolute()
    results = {}
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        prepare(args.repos, work)
        for case in CASES:
            results[case[0]] = inspect(work, compiler, extractor, *case, record=recording)
        if recording:
            data = dict(format=1, pins=measure.PINS, crates=results,
                        compiler=digest(compiler), extractor=digest(extractor),
                        workload=digest(work/'workload.rt'),
                        interfaces={str(base.with_suffix(ext)): digest(ROOT/base.with_suffix(ext))
                                    for base in measure.STD for ext in ('.rti', '.rtc')})
            if args.baseline:
                compare(json.loads(args.baseline.read_text()), data)
                print('PASS complete MIR, projections and typed frame inventories match')
            if args.record:
                with args.record.open('x') as out:
                    json.dump(data, out, sort_keys=True, indent=2)
                    out.write('\n')


if __name__ == '__main__':
    main()
