#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Build the same handler program for both transfer strategies."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
sys.path.insert(0, str(ROOT.parent / 'docs/effect-design/evidence/composable'))
import measure
import perf

DEPTHS = (1, 4, 16)
COUNTS = (1, 10, 1000)
MODES = ('reply', 'refusal', 'forward', 'external')


def source():
    text = (HERE / 'input.rt').read_text()
    for d in range(1, max(DEPTHS)):
        text += f"""
fn layer{d}(n: u32, mode: u32) -> bool {{
    let answer = handle {{ layer{d-1}(n, mode) }} with {{
        forward Lookup.previous(key) => route(key, mode),
    }};
    answer.unwrap_or(false)
}}
"""
    for d in DEPTHS:
        text += f"""
fn root{d}(n: u32, mode: u32) -> bool {{
    let answer = handle {{ layer{d-1}(n, mode) }} with {{
        Lookup.previous(key) => decide(key, mode),
    }};
    answer.unwrap_or(false)
}}
"""
    return text


def build(work, backend, instrumented, compiler):
    target = backend + ('.counts' if instrumented else '')
    original = work / 'input.rt'
    original.write_text(source())
    lowered = work / (backend + '.rt')
    subprocess.run([sys.executable, '-B', ROOT/'compiler/cli/scoped/suspend.py',
                    *(['--backend', 'local'] if backend == 'local' else []),
                    original, '-o', lowered], cwd=ROOT, check=True)
    app = work / (target + '.main.rt')
    runtime = ROOT / 'effects/resumable/src'
    text = lowered.read_text() + '\n' + (HERE / 'driver.rt').read_text()
    extra = []
    if instrumented:
        text, runtime, extra = instrument(work, target, text, runtime)
    app.write_text(text)
    deps = ',meter' if instrumented else ''
    subprocess.run([compiler, 'build', '--unproved', '--baseline', '--crate-name', 'app',
                    *measure.FLAGS, '--output', work / target, *perf.STANDARD, *extra,
                    f'resumable={runtime}/lib.rt,core{deps}', f'app={app},core,std,resumable{deps}'],
                   cwd=ROOT, check=True)


EVENTS = ['publication', 'reply', 'refusal', 'forward', 'resume', 'external_poll', 'peer_poll',
          'external_wake', 'cell_set', 'cell_replace', 'wait_poll', 'scope_poll', 'relay_poll',
          'run_poll', 'wake_call', 'channel_new']


def instrument(work, target, source, runtime):
    root = work / (target + '.runtime')
    shutil.copytree(runtime, root, dirs_exist_ok=True)
    original = (root / 'lib.rt').read_text()
    output = []
    polls = iter(['wait_poll', 'scope_poll', 'relay_poll'])
    hits = []
    for line in original.splitlines():
        key = None
        if '.set(' in line:
            key = 'cell_set'
        elif '.replace(' in line:
            key = 'cell_replace'
        elif 'context.waker().wake_by_ref();' in line:
            key = 'wake_call'
        elif 'if let Poll::Ready(output) = F::poll' in line:
            key = 'run_poll'
        elif 'Self { stage: Cell::new(' in line:
            key = 'channel_new'
        if 'fn poll(&pin mut self,' in line:
            output.append(line)
            key = next(polls)
            line = ''
        if key:
            output.append(f'        meter::add({EVENTS.index(key)});')
            hits.append(key)
        output.append(line)
    expected = [12, 4, 1, 1, 1, 1, 2, 1]
    if [hits.count(key) for key in EVENTS[8:]] != expected:
        raise ValueError(f'channel implementation changed {hits}')
    (root / 'lib.rt').write_text('\n'.join(output) + '\n')
    for index, key in enumerate(EVENTS[:8]):
        marker = '/*' + key + '*/'
        if source.count(marker) != (2 if key in ('reply', 'refusal') else 1):
            raise ValueError('missing marker ' + marker)
        source = source.replace(marker, f'meter::add({index});')
    source = source.replace('fn main() -> u8 {', 'fn run_admissions() -> u8 {')
    source = source.replace('/*begin*/', 'PHASE.store(1, Relaxed);')
    source = source.replace('/*end*/', 'PHASE.store(2, Relaxed);')
    allocator = (measure.HERE / 'allocator.rt').read_text()
    allocator = allocator.replace('#[unconfined]\nfn main()', '#[partial]\n#[unconfined]\nfn main()')
    allocator = allocator.replace('let calibration = snapshot(12);', 'let calibration = snapshot(12); meter::dump();')
    return source + '\n' + allocator, root, [f'meter={HERE / "meter.rt"},core,std']


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--compiler', type=Path, default=ROOT / 'build/effects')
    args = parser.parse_args()
    directory = args.directory.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    for backend in ('channel', 'local'):
        for diagnostic in (False, True):
            build(directory, backend, diagnostic, args.compiler.resolve())
