#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Replay the linked cache client with both kinds of cancellation."""
import argparse
from pathlib import Path
import re
import sys

from source import ORIGINAL, modules

HERE = Path(__file__).resolve().parent
PROOFS = HERE.parents[1]
sys.path.insert(0, str(PROOFS / 'local'))
import link
from storage import quotation


def stage(work, library, emitted):
    bodies = link.render.collect(emitted, stack=True, dependencies=[library.with_suffix('')])
    groups = link.render.bodies(bodies, header='stack')
    if len(groups) != 14:
        raise ValueError('expected all fourteen typed cache bodies')
    src = link.placement.modules(work, quotation(groups), proof=None)
    files = {'Call': PROOFS / 'erasure/poll/Call.antt',
             'Continuations': PROOFS.parent / 'semantics/src/Continuations.antt'}
    for directory, names in [
            (HERE.parent, 'World Install Callback Return Replay Auto Closure CallTree AutoWorld Parse Protocol Monitor Cut Ledger MachineLedger ScopedFold OneShot ActionPath'),
            (PROOFS / 'local', 'Walk Bindings Boundary Publication Reply Trace Steps Execution Forced Recorded Meter'),
            (HERE, 'Observe CacheLedger')]:
        for name in names.split():
            files[name] = directory / (name + '.antt')
    texts = {name: path.read_text().replace('Rattle.', 'TreeBudget.') for name, path in files.items()}
    texts.update(modules(ORIGINAL.read_bytes().decode(), emitted.read_bytes().decode()))
    with (src / 'Lib.antt').open('a') as lib:
        for name, text in texts.items():
            (src / (name + '.antt')).write_text(text)
            lib.write('pub mod ' + name + '\n')
    proof = (HERE / 'Run.antt.in').read_text()
    prefix, body = proof.split('abbrev placement :')
    (src / 'Coverage.antt').write_text(prefix + link.coverage(groups) + 'abbrev placement :' + body)
    return src


def reject(work, src, library, app):
    path = src / 'Coverage.antt'
    original = path.read_text()
    bad = (HERE / 'Invalid.antt.in').read_text()
    try:
        path.write_text(original + '\n' + bad)
        result = link.placement.verdict(work, src, 'wrong', [library, app])
        if (not result.returncode or (work / 'wrong').exists()
                or result.stdout.count('error:') != 8):
            raise ValueError('expected eight false observations to fail\n' + result.stdout)
    finally:
        path.write_text(original)
    print('PASS rejected missing case, exchanged cancellation scopes and three count errors, two pricing errors and altered intermediate answer')


def kernels(work, library, app):
    text = (work / 'src/Coverage.antt').read_text()
    goals = re.findall(r'^pub (\w+) :', text, re.M)
    if (not {'functions', 'start', 'found', 'calls', 'memory', 'thread', 'machine',
             'correspondence', 'accounting', 'observed', 'cuts', 'every_step', 'source_trace', 'source_budget', 'weighted', 'action_output', 'source_output'} <= set(goals)
            or len([name for name in goals if name.startswith('linked_')]) != 14):
        raise ValueError('incomplete linked cache proof')
    link.placement.kernels(work, goals=(), coverage_goals=goals, caches=[
        library.with_suffix('.contracts.cache'), library.with_suffix('.theorem.cache'),
        app.with_suffix('.theorem.cache')],
        extra_goals=['TreeBudget.SourceExecution.' + name
                     for name in ('hit', 'stopped', 'refused', 'counts')] + [
                         'TreeBudget.Observe.charge', 'TreeBudget.Observe.count',
                         'TreeBudget.Recorded.run', 'TreeBudget.ActionPath.recorded',
                         'TreeBudget.OneShot.preserves', 'TreeBudget.MachineLedger.every'])


def run(work, library, app, emitted):
    work.mkdir()
    src = stage(work, library, emitted)
    result = link.placement.verdict(work, src, 'checked', [library, app])
    if (result.returncode or link.AUDIT not in result.stdout.splitlines()
            or (work / 'checked.axioms').exists()
            or not (work / 'checked.cache/TreeBudget.Coverage.oantt').is_file()):
        raise ValueError(result.stdout)
    print('PASS linked cache trace, both cancellation scopes and successful execution')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kernels', action='store_true')
    parser.add_argument('--mutations', action='store_true')
    parser.add_argument('--binary', type=Path)
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--library', type=Path, required=True)
    parser.add_argument('--app', type=Path, required=True)
    parser.add_argument('--emitted', type=Path, required=True)
    args = parser.parse_args()
    run(args.work, args.library, args.app, args.emitted)
    if args.binary and args.binary.read_bytes() != (args.work / 'checked').read_bytes():
        raise ValueError('adding the proof changed the executable')
    if args.mutations:
        reject(args.work, args.work / 'src', args.library, args.app)
    if args.kernels:
        kernels(args.work, args.library, args.app)
