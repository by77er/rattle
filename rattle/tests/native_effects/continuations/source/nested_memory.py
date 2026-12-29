#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check the nested machine memory replay independently of the linked client."""
import argparse
from pathlib import Path
import tempfile

from stack import HERE, elaborate, need
from world import prepare, kernels


def check(root, charged=False):
    prepare(root)
    src = root / 'src'
    with (src / 'Lib.antt').open('a') as lib:
        clients = ('ChargedWorld', 'ChargedTape') if charged else ('NestedPick', 'NestedTape', 'NestedBound')
        for name in ('Slots', 'NestedWorld', 'Space', *clients):
            lib.write(f'pub mod {name}\n')
            text = (HERE / (name + '.antt')).read_text()
            (src / (name + '.antt')).write_text(text.replace('TreeBudget.', 'Rattle.'))
    result = elaborate(root, capture_output=True, text=True)
    need(result.returncode == 0, result.stdout + result.stderr)


def mutations(root, charged=False):
    cases = [
            ('ChargedWorld', 'stale counter read', '(load q 1 1, read 1)', '(load q 1 1, read 0)', 'retire'),
            ('ChargedWorld', 'double free', '(free_stack q 1, tt)', '(free_stack (S.address p 3) 8, tt)', 'retire'),
            ('ChargedWorld', 'missing short release', 'ending false = [ (free_stack (S.address p 0) 1, tt) ]',
             'ending false = []', 'retire'),
            ('ChargedWorld', 'unexpected short read', 'ending false = [ (free_stack',
             'ending false = [ (load (S.address p 0) 1 1, read 1), (free_stack', 'retire'),
            ('ChargedWorld', 'invented access in short history', '.history.accesses ≡ 16',
             '.history.accesses ≡ 17', 'retirement'),
            ('ChargedTape', 'short release consumes an allocation', 'retire a false tape e =\n      (tt, e.1, tape',
             'retire a false tape e =\n      (tt, e.1, after tape 1', 'retire'),
            ('ChargedTape', 'ignored counter allocation', 'W.initial 1 1 (xs 0) 1', 'W.initial 1 1 (xs 1) 1',
             'choose')] if charged else [
            ('Space', 'null fallback', 'choose w 0 1 x 1', 'choose w 0 1 x 0', 'arm'),
            ('NestedPick', 'ignored ninth choice', '(raw 8) (refl', '(raw 7) (refl', 'choose'),
            ('NestedTape', 'allocation did not consume choice', 'e16.1, after tape 9',
             'e16.1, after tape 8', 'replay')]
    for name, label, before, after, claim in cases:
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
    parser.add_argument('--charged', action='store_true', help='check the four-block metered program')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder)
        check(path, args.charged)
        if args.kernels:
            selected = ['Rattle.ChargedWorld.run', 'Rattle.ChargedWorld.standard',
                        'Rattle.ChargedWorld.run_for', 'Rattle.ChargedWorld.retire',
                        'Rattle.ChargedWorld.retirement', 'Rattle.ChargedTape.replay_for',
                        'Rattle.ChargedTape.clean_for',
                        'Rattle.Space.room', 'Rattle.Space.choose', 'Rattle.Space.pointer',
                        'Rattle.ChargedTape.choose', 'Rattle.ChargedTape.replay',
                        'Rattle.ChargedTape.clean', 'Rattle.ChargedTape.uniform'] if args.charged else [
                           'Rattle.NestedWorld.run', 'Rattle.NestedWorld.retired',
                           'Rattle.Space.room', 'Rattle.Space.arm', 'Rattle.Space.pointer',
                           'Rattle.NestedPick.choose', 'Rattle.NestedTape.replay', 'Rattle.NestedTape.clean',
                           'Rattle.NestedBound.nine', 'Rattle.NestedBound.uniform']
            kernels(path, selected)
        if args.mutations:
            mutations(path, args.charged)
