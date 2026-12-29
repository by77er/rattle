#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Keep a real linked settlement theorem and change only the local decision."""
import argparse
from pathlib import Path
import tempfile

from link import linked, render


def reject(stem):
    source = stem.with_suffix('.rt').read_text()
    if source.count('attempt == cancel_at') != 1:
        raise ValueError('expected exactly one decision')
    with tempfile.TemporaryDirectory() as scratch:
        work = Path(scratch)
        altered = work/'app.rt'
        altered.write_text(source.replace('attempt == cancel_at', 'attempt != cancel_at'))
        start = source.encode().index(b'attempt == cancel_at')
        groups = render.bodies(render.collect(altered, stack=True), header='stack')
        owner, = [group['stack'][0][0] for group in groups
                  if any(row[4] == 'binary' and int(row[1]) <= start < int(row[1])+int(row[2])
                         for row in group['stmt'])]
        try:
            linked(work, altered, stem.with_suffix('.theorem'), stem)
        except ValueError as exc:
            if not all(part in str(exc) for part in (f'linked.functions {owner}', 'lower_function', 'M.eq', 'M.ne')):
                raise
            print(f'PASS changed decision rejected in linked_{owner}')
        else:
            raise ValueError('accepted an inverted handler decision')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('binary', type=Path)
    reject(parser.parse_args().binary.resolve())
