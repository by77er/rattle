#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Probe the size of the enclosing Scope and its child outside timing."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path('tests/native_effects/continuations').resolve()))
import control
sys.path.insert(0, str(Path('compiler/cli/scoped').resolve()))
from combined import Program

BASE = 'a223f9ddd'
AFTER = 'd37a27ad7'
HEADER = """
use core::sync::atomic::{AtomicUsize, Ordering};
static BYTES: AtomicUsize = AtomicUsize::new(0);
"""
MAIN = """
fn main() -> u8 {
    let _a = run(false, 42, true, 0, 0);
    let n = BYTES.load(Ordering::SeqCst);
    let _b = run(true, 42, true, 0, 0);
    assert!(n == BYTES.load(Ordering::SeqCst));
    assert!(n > 0 && n < 2040 && n % 8 == 0);
    (n / 8) as u8
}
"""


def layout(tmp, src, runtime, variable):
    # Insert only *outside* the suspended body. A successful process
    # returns the number of eight-byte units, never a truncated byte count.
    anchor = {'rattle_scope_body': 'let rattle_scope_1_future =',
              'rattle_scope_1_future': '::resumable::run(rattle_scope_1_future)'}[variable]
    prefix = src.split('fn main() -> u8 {')[0]
    if src.count('fn main() -> u8 {') != 1 or prefix.count(anchor) != 1:
        raise ValueError('unrecognized control')
    observe = f'BYTES.store(core::mem::size_of_val(&{variable}), Ordering::SeqCst); '
    path = tmp / 'probe.rt'
    path.write_text(HEADER + prefix.replace(anchor, observe + anchor) + MAIN)
    output = tmp / 'probe'
    subprocess.run(['build/effects', 'build', '--unproved', '--threads', '1',
                    '--crate-name', 'app', '--output', output, '--library-crates', 'core',
                    'core=library/core/src/lib.rt', f'resumable={runtime},core',
                    f'app={path},core,resumable'], check=True)
    code = subprocess.run([output], timeout=10).returncode
    if code < 1 or code >= 255:
        raise ValueError(f'failed size probe: {code}')
    return code * 8


def layouts():
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        results = {}
        for rev in (BASE, AFTER):
            runtime = work / rev
            runtime.mkdir()
            for name in ('lib.rt', 'choice.rt', 'once.rt'):
                data = subprocess.check_output(['git', 'show', f'{rev}:rattle/effects/resumable/src/{name}'])
                (runtime / name).write_bytes(data)
            results[rev] = {}
            for stage in (4, 5):
                src = Program(control.source('channel', stage, False)).emit()
                results[rev][stage] = {
                    key: layout(work, src, runtime / 'lib.rt', var)
                    for key, var in [('child_bytes', 'rattle_scope_body'),
                                     ('scope_bytes', 'rattle_scope_1_future')]}
        return results


if __name__ == '__main__':
    print(json.dumps(layouts(), indent=2))
