#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Matched settlement control. Run inside rattle/ with prepared tools."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import reference
import samples

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/'settlement'))
import matched
import study

REPEATS = 1048576
KINDS = ('channel', 'future')
TRACE = """
use core::cell::Cell;
fn observe(events: &Cell<u8>, attempt: u8, stop: u8) {
    if attempt == 0 || attempt > 3 {
        events.set(255);
    } else {
        let digit = if attempt == stop { attempt.saturating_add(4) } else { attempt };
        events.set(events.get().saturating_mul(10).saturating_add(digit));
    }
}
"""


def replace(src, old, new, count=1):
    if src.count(old) != count:
        raise ValueError(f'expected {count} copies of {old}')
    return src.replace(old, new)


def source(kind, stage, trace):
    if kind not in KINDS or stage not in (4, 5):
        raise ValueError('unknown control')
    body = study.source('effects', stage) if kind == 'channel' else matched.source(stage)
    src = body + study.driver(stage, opaque=True, repeats=1 if trace else REPEATS)
    if not trace:
        return src
    # Only the instrumented variants record decisions. The independent fixture
    # oracle supplies the expected number of attempts and final review flag.
    src = TRACE + src
    src = replace(src, 'cancel_at: u8)', 'cancel_at: u8, events: &Cell<u8>)', 3)
    src = replace(src, ', cancel_at)', ', cancel_at, events)', 3)
    src = replace(src, 'let book = reconcile(', 'let events = Cell::new(0u8);\n    let book = reconcile(')
    src = replace(src, 'core::hint::black_box(cancel_at));', '''core::hint::black_box(cancel_at), &events);
    let expected = match attempts {
        0 => 0,
        1 => if review { 5 } else { 1 },
        2 => if review { 16 } else { 12 },
        3 => if review { 127 } else { 123 },
        _ => return false,
    };
    if events.get() != expected { return false; }''')
    if kind == 'channel':
        src = replace(src, '=> if attempt == cancel_at { None } else { Some(()) },',
                      '=> { observe(events, attempt, cancel_at); if attempt == cancel_at { None } else { Some(()) } },')
    else:
        for attempt in range(1, 4):
            cond = f'if cancel_at == {attempt}'
            src = replace(src, cond, f'observe(events, {attempt}, cancel_at);\n    {cond}')
    return src


def build(path, kind, dest):
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)/'out'
        cmd = [sys.executable, '-B', 'compiler/cli/scoped/check.py', '--core', '--native']
        if kind == 'channel':
            cmd.append('--suspend')
        subprocess.run(cmd + ['-o', out, f'app={path}'], check=True)
        exe = out/'checked/app'
        subprocess.run([exe], check=True, timeout=30)
        shutil.copy2(exe, dest)
        return dict(binary_sha256=study.digest(dest), bytes=exe.stat().st_size,
                    answer_names=study.answers(out/'app/app.theorem.cache'))


def prepare(folder, libraries):
    folder.mkdir()
    paths = {}
    for stage in (4, 5):
        for kind in KINDS:
            for trace in (True, False):
                name = f'{stage}-{kind}' + ('-trace' if trace else '')
                path = folder/(name + '.rt')
                path.write_text(source(kind, stage, trace))
                paths[name] = path
    inputs = [f'{name}={path}' for name, path in paths.items()]
    args = ['--opaque', '--repeats', str(REPEATS)]
    manifest = folder/'reference.json'
    reference.record(manifest, reference.snapshot(Path.cwd(), libraries, inputs, args), False)
    builds = {}
    for name, path in paths.items():
        print(name, flush=True)
        builds[name] = build(path, name.split('-')[1], folder/name)
    reference.record(manifest, reference.snapshot(Path.cwd(), libraries, inputs, args), True)
    (folder/'builds.json').write_text(json.dumps(builds, indent=2)+'\n')


def measure(folder):
    builds = json.loads((folder/'builds.json').read_text())
    for stage in (4, 5):
        for kind in KINDS:
            name = f'{stage}-{kind}'
            if study.digest(folder/name) != builds[name]['binary_sha256']:
                raise ValueError('binary changed before measurement')
        result = samples.measure(folder/f'{stage}-future', folder/f'{stage}-channel',
                                 workload=f'settlement-{stage}', gate='regression',
                                 cases=REPEATS * len(study.CASES))
        # This compares two controls. No candidate backend is being judged.
        result['gate'] = 'baseline'
        result['summary'].pop('limit')
        result['summary'].pop('decision')
        result['roles'] = {'reference': 'future', 'candidate': 'channel'}
        with (folder/f'samples-{stage}.json').open('x') as f:
            json.dump(result, f, indent=2)
            f.write('\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('prepare', 'measure'))
    parser.add_argument('folder', type=Path)
    parser.add_argument('--libraries', type=Path, default=Path('../..'))
    args = parser.parse_args()
    os.environ['RATTLE'] = str(Path('build/effects').absolute())
    if args.action == 'prepare':
        prepare(args.folder.absolute(), args.libraries.absolute())
    else:
        measure(args.folder.absolute())
