#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Build and certify a fresh native core suspension bundle.

From rattle/ with the request extractor and typed quotation tool built:

  python3 -B tests/native_effects/continuations/erasure/certify.py \\
      input=tests/native_effects/resumable/input.rt \\
      app=tests/native_effects/resumable/handled.rt -o out

Crates are ordered producers first. --headers supplies the compiler interfaces
for the independent quotation check. Use --kernels to recheck proof caches.
To exercise stale artifact and publication controls on this example, run
SCOPED_BUNDLE=out python3 -B tests/native_effects/continuations/erasure/test_certify.py
and set REQUEST_EXTRACTOR if you used a custom --extractor.
"""
import argparse
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import bundle
from placement import ROOT

# The erasure checker already has a different module named check.
SCOPED = ROOT/'compiler/cli/scoped'
sys.path.insert(0, str(SCOPED))
spec = importlib.util.spec_from_file_location('scoped_check', SCOPED/'check.py')
scoped = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scoped)
import combined
import frames
import resolution
import source_inventory


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def snapshot(directory):
    return {str(p.relative_to(directory)):digest(p) for p in directory.rglob('*') if p.is_file()}


def originals(inputs):
    sources = {}
    for spec in inputs:
        crate, sep, path = spec.partition('=')
        if not sep or not scoped.NAME.fullmatch(crate) or crate in sources:
            raise ValueError(f'expected unique crate=source, got {spec}')
        sources[crate] = Path(path).resolve(strict=True)
    if not sources:
        raise ValueError('missing application')
    return sources


def source_snapshot(sources):
    inputs = {crate:digest(path) for crate, path in sources.items()}
    for crate, path in sources.items():
        if path.parent.name == 'src':
            for kind in ('specs', 'proofs'):
                inputs[crate, kind] = snapshot(path.parent.parent/kind)
    for kind in ('src', 'specs', 'proofs'):
        inputs['resumable', kind] = snapshot(ROOT/'effects/resumable'/kind)
    return inputs


def require_bytes(path, expected):
    if path.read_bytes() != expected:
        raise ValueError(f'stale staged artifact: {path.name}')


def rebuild(stage, sources):
    """Replay elaboration in dependency order without consuming staged exports."""
    programs, summaries = [], []
    for crate, original in sources.items():
        program = combined.Program(original.read_text(), crate, summaries)
        programs.append(program)
        summary = program.summary()
        summaries.append(summary)
        require_bytes(stage/crate/'src'/original.name, program.emit().encode())
        require_bytes(stage/crate/'effects.json', (json.dumps(summary, indent=2, sort_keys=True)+'\n').encode())
    inventory = source_inventory.inventory(programs)
    require_bytes(stage/'suspensions.json', (json.dumps(inventory, indent=2)+'\n').encode())
    routes = [r for p in programs for r in p.direct.routes]
    for crate in sources:
        routes.extend(inventory['crates'][crate]['routes'])
    require_bytes(stage/'routes.json', (json.dumps(routes, indent=2)+'\n').encode())
    return programs, routes


def validate(stage, sources):
    """Independently regenerate projections and their linked obligations."""
    programs, routes = rebuild(stage, sources)
    ordered = list(bundle.sources(stage))
    if [crate for crate, _ in ordered] != ['resumable', *sources]:
        raise ValueError('staged crate order differs from inputs')
    if {p.stem for p in stage.glob('*.ir')} != {crate for crate, _ in ordered}:
        raise ValueError('incomplete MIR inventory')
    with tempfile.TemporaryDirectory() as directory:
        scratch = Path(directory)
        projections = []
        headers = []
        base = ROOT/'bazel-bin/library/core/core'
        for crate, src in ordered:
            headers.extend(['--interface', base.with_suffix('.rti'),
                            '--codegen-interface', base.with_suffix('.rtc')])
            args = ['--threads', '1', '--crate-name', crate, '--library-crates', 'core', *headers]
            projection = scratch/f'{crate}.ir'
            resolution.extract(ROOT, args, src, projection, coroutines=True)
            for file in (projection, projection.with_suffix('.frames')):
                require_bytes(stage/file.name, file.read_bytes())
            projections.append(projection)
            (scratch/crate).mkdir()
            base = stage/crate/crate
        frames.audit(scratch, programs, projections)
        for crate in sources:
            require_bytes(stage/crate/'frames.json', (scratch/crate/'frames.json').read_bytes())
        companion = scoped.standalone(projections, routes, bind_frames=True)
        require_bytes(stage/'checked/Lib.antt', companion.encode())


def certify(output, inputs, headers=None, kernels=False):
    sources = originals(inputs)
    output = output.absolute()
    if output.exists() or output.is_symlink():
        raise ValueError('choose a new output directory')
    initial = source_snapshot(sources)
    with tempfile.TemporaryDirectory(dir=output.parent) as directory:
        stage = Path(directory)/'bundle'
        scoped.check(stage, inputs, None, core=True, suspend=True, native=True, emit_mir=True)
        built = snapshot(stage)
        validate(stage, sources)
        bundle.check(stage, headers, kernels)
        if initial != source_snapshot(sources) or snapshot(stage) != built:
            raise ValueError('source or staged bundle changed during certification')
        if output.exists() or output.is_symlink():
            raise ValueError('output appeared during certification')
        stage.rename(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('crates', nargs='+', metavar='crate=source')
    parser.add_argument('-o', '--output', type=Path, required=True)
    parser.add_argument('--headers', type=Path)
    parser.add_argument('--extractor', type=Path, help='path to the native requests projection tool')
    parser.add_argument('--kernels', action='store_true')
    args = parser.parse_args()
    if args.extractor:
        resolution.EXTRACTOR = args.extractor.resolve()
    try:
        certify(args.output, args.crates, args.headers.resolve() if args.headers else None, args.kernels)
    except (KeyError, OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f'error: {error}\n')


if __name__ == '__main__':
    main()
