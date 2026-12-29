#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check the proof generator's pending joins against a conditional reborrow.

This tests its automatic derivation, without any by-hand proof selections.
An extracted context alone does not certify the generated proof.
"""
import argparse
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'compiler/cli/requests'))
from frame_binding import frames


def check(work, extractor):
    source = Path(__file__).with_suffix('.rt')
    typed = work / 'app.frames'
    core = ROOT / 'bazel-bin/library/core'
    inputs = ['mir', '--threads', '1', '--crate-name', 'app', '--library-crates', 'core',
              '--interface', core / 'core.rti', '--codegen-interface', core / 'core.rtc']
    baseline, output = work / 'baseline.ir', work / 'app.ir'
    subprocess.run([extractor, *inputs, '--output', baseline, source], check=True)
    subprocess.run([extractor, '--coroutines', typed, *inputs, '--output', output, source], check=True)
    assert baseline.read_bytes() == output.read_bytes(), 'inventory changed the MIR projection'

    records = frames(typed.read_text())
    [body] = [r for r in records.values() if r['await']]
    [(sensitive, count)] = body['solution']
    assert sensitive == 'true'
    [(point, loan)] = body['loan']
    assert 0 <= int(loan) < int(count)
    [(variable, place, access)] = [row[1:] for row in body['borrow'] if row[0] == point]
    assert access == 'Unique'
    assert any(row[0] == place and row[1] == '0' and row[-1] == 'Deref' for row in body['place'])
    first, second = body['await']
    assert variable in first[10:] and variable not in second[10:]
    assert body['alive'] == [[first[1], first[0], loan], [second[1], second[0]]]
    print('PASS conditional reborrow lives across only the first await')

    # Moving the write before the return test would invalidate the returned loan.
    bad = work / 'invalid.rt'
    text = source.read_text()
    write = '    *p = 9;\n'
    assert text.count(write) == 1
    bad.write_text(text.replace(write, '').replace('    if early', write + '    if early'))
    rejected, invalid = work / 'bad.frames', work / 'bad.ir'
    result = subprocess.run([extractor, '--coroutines', rejected, *inputs, '--output', invalid, bad],
                            capture_output=True, text=True)
    assert result.returncode and 'assigned while it is borrowed' in result.stderr, result.stderr
    assert not rejected.exists() and not invalid.exists()
    print('PASS rejected a write through a reference with a live reborrow')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--extractor', type=Path, default=ROOT / 'bazel-bin/compiler/cli/requests/requests')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temporary:
        check(Path(temporary), args.extractor)
