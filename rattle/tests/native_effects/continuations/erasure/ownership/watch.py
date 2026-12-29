#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Small kernel check for local preservation, without a linked application."""
import argparse
import json
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1] / 'source'
sys.path.insert(0, str(SOURCE))
from parse import kernels
from stack import ROOT, elaborate


def check(work, replay):
    src = work / 'src'
    src.mkdir()
    mounts = {'Rattle' + name: str(ROOT / 'logic/semantics' / name.lower())
              for name in ('Trees', 'Machine', 'Denotation', 'Integers', 'Language', 'Memory')}
    mounts.update(std=str((ROOT / 'antt/lib').resolve()),
                  native=str((ROOT / 'antt/lib/native').resolve()))
    (work / 'antt-project.json').write_text(json.dumps({
        'name': 'TreeBudget', 'mounts': mounts, 'native-extensions': ['nat', 'char', 'string']
    }))
    with (src / 'Lib.antt').open('w') as lib:
        for folder, names in (
                (SOURCE, 'Auto CallTree Callback Closure Install Parse Replay Return World AutoWorld'),
                (SOURCE.parent / 'local', 'Bindings Boundary Publication Reply Steps Trace Walk'),
                (HERE.parent / 'poll', 'Call'), (HERE, 'Reach Turn Watch WorldCuts')):
            for name in names.split():
                text = (folder / f'{name}.antt').read_text()
                (src / f'{name}.antt').write_text(text.replace('Rattle.', 'TreeBudget.'))
                lib.write(f'pub mod {name}\n')
    elaborate(work, check=True)
    if replay:
        kernels(work, ['TreeBudget.Watch.untouched', 'TreeBudget.WorldCuts.at', 'TreeBudget.WorldCuts.certified'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kernels', action='store_true')
    options = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp), options.kernels)
