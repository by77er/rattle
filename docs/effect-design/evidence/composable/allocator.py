# SPDX-License-Identifier: Apache-2.0
"""Count global allocator calls in separate instrumented benchmark builds."""
import json
from pathlib import Path
import subprocess as sp


def probe(root, source, compiler, flags, libraries, cwd):
    text = source.read_text()
    edits = {
        'fn main() -> u8': 'fn run_admissions() -> u8',
        'requests: Slots::new(1) };': 'requests: Slots::new(1) };\n    PHASE.store(1, Relaxed);',
        'if server.connections.free()': 'PHASE.store(2, Relaxed);\n    if server.connections.free()',
    }
    for anchor, replacement in edits.items():
        if text.count(anchor) != 1:
            raise RuntimeError(f'allocator probe cannot identify {anchor}')
        text = text.replace(anchor, replacement)
    program = root / 'meter.rt'
    program.write_text(text + '\n' + Path(__file__).with_suffix('.rt').read_text())
    binary = root / 'meter'
    sp.run([compiler, 'build', '--unproved', '--baseline', '--crate-name', 'bench',
            *flags, '--output', binary, *libraries,
            f'bench={program},core,rattle_service,async_core,rattle_async,async_kit,std'],
           cwd=cwd, check=True)
    fields = ('allocate', 'allocate_zeroed', 'reallocate', 'deallocate')
    phases = ('setup', 'admissions', 'finish', 'calibration')
    results = []
    for _ in range(3):
        rows = json.loads(sp.check_output([binary], text=True, timeout=20))
        if rows[-1] != [1, 1, 1, 2]:
            raise RuntimeError(f'global allocator calibration failed: {rows[-1]}')
        results.append({phase: dict(zip(fields, values, strict=True))
                        for phase, values in zip(phases, rows, strict=True)})
    if results.count(results[0]) != len(results):
        raise RuntimeError(f'allocator measurements varied across runs: {results}')
    return results[0]


def check():
    """Rerun only the allocator experiment against the published checked sources."""
    import argparse
    import hashlib
    import tempfile
    import measure
    import perf

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('repos', type=Path, help='parent of rattle-service and rattle-async')
    args = parser.parse_args()
    report = json.loads((measure.HERE / 'baseline.json').read_text())
    if not report['complete'] or report['library_revisions'] != measure.PINS:
        raise RuntimeError('benchmark revisions differ from the checked baseline')
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        measure.snapshot(args.repos, root)
        for name in ('explicit', 'scoped'):
            source = measure.write_client(root, name)
            expected = report['consumer'][name]['counts']['checked_source_sha256']
            if hashlib.sha256(source.read_bytes()).hexdigest() != expected:
                raise RuntimeError(f'{name} source changed, rerun measure.py with --timing')
            actual = probe(root, source, measure.COMPILER, measure.FLAGS,
                           perf.dependencies(root), measure.RATTLE)
            print(name, json.dumps(actual), flush=True)
            if actual != report['performance_only'][name]['allocator_calls']:
                raise RuntimeError(f'{name} allocator counts differ from the published run')


if __name__ == '__main__':
    check()
