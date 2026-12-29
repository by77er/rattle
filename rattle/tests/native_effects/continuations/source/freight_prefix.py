#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check freight prefix metering and the observer without linking the application."""
import json
from pathlib import Path
import tempfile

from parse import kernels
from stack import HERE, ROOT, elaborate


def prepare(work):
    src = work / 'src'
    src.mkdir()
    mounts = {'Rattle' + name: str(ROOT / 'logic/semantics' / name.lower())
              for name in ('Trees', 'Machine', 'Denotation', 'Integers', 'Language', 'Memory')}
    mounts.update(std=str((ROOT / 'antt/lib').resolve()),
                  native=str((ROOT / 'antt/lib/native').resolve()))
    (work / 'antt-project.json').write_text(json.dumps({
        'name': 'Rattle', 'mounts': mounts, 'native-extensions': ['nat', 'char', 'string']
    }))
    files = {
        'Call': HERE.parent / 'erasure/poll/Call.antt',
        'Continuations': HERE.parents[1] / 'semantics/src/Continuations.antt',
        'Orders': HERE / 'Freight.antt',
    }
    for directory, modules in [
            (HERE.parent / 'local', 'Steps Execution Forced Meter'),
            (HERE, 'Callback Install World Protocol Monitor Cut FreightTrace FreightPrefix')]:
        for name in modules.split():
            files[name] = directory / (name + '.antt')
    with (src / 'Lib.antt').open('w') as lib:
        for name, path in files.items():
            text = path.read_text().replace('TreeBudget.', 'Rattle.').replace('Freight.', 'Rattle.')
            (src / (name + '.antt')).write_text(text)
            lib.write('pub mod ' + name + '\n')


def run(work):
    prepare(work)
    elaborate(work, check=True)
    kernels(work, ['Rattle.FreightPrefix.every', 'Rattle.FreightPrefix.balance',
                   'Rattle.FreightPrefix.checked', 'Rattle.FreightPrefix.metered', 'Rattle.Cut.every'])


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as folder:
        run(Path(folder))
