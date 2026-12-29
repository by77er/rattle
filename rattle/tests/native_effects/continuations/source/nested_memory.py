#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check the nested machine memory replay independently of the linked client."""
import argparse
from pathlib import Path
import tempfile

from stack import HERE, elaborate, need
from world import prepare, kernels


def check(root):
    prepare(root)
    src = root / 'src'
    with (src / 'Lib.antt').open('a') as lib:
        for name in ('Slots', 'NestedWorld', 'Space', 'NestedPick', 'NestedTape', 'NestedBound'):
            lib.write(f'pub mod {name}\n')
            text = (HERE / (name + '.antt')).read_text()
            (src / (name + '.antt')).write_text(text.replace('TreeBudget.', 'Rattle.'))
    elaborate(root, check=True, capture_output=True)


def mutations(root):
    for name, label, before, after, claim in [
            ('Space', 'null fallback', 'choose w 0 1 x 1', 'choose w 0 1 x 0', 'arm'),
            ('NestedPick', 'ignored ninth choice', '(raw 8) (refl', '(raw 7) (refl', 'choose'),
            ('NestedTape', 'allocation did not consume choice', 'e16.1, after tape 9',
             'e16.1, after tape 8', 'replay')]:
        file = root / 'src' / (name + '.antt')
        original = file.read_text()
        need(original.count(before) == 1, 'stale mutation ' + label)
        file.write_text(original.replace(before, after))
        result = elaborate(root, capture_output=True, text=True)
        log = result.stdout + result.stderr
        need(result.returncode and f'in `{claim}`' in log, 'unexpected diagnostic ' + label + '\n' + log[-1000:])
        file.write_text(original)
        print('rejected', label)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kernels', action='store_true')
    parser.add_argument('--mutations', action='store_true')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder)
        check(path)
        if args.kernels:
            kernels(path, ['Rattle.NestedWorld.run', 'Rattle.NestedWorld.retired',
                           'Rattle.Space.room', 'Rattle.Space.arm', 'Rattle.Space.pointer',
                           'Rattle.NestedPick.choose', 'Rattle.NestedTape.replay', 'Rattle.NestedTape.clean',
                           'Rattle.NestedBound.nine', 'Rattle.NestedBound.uniform'])
        if args.mutations:
            mutations(path)
