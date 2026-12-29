#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Observe the stock and carrier operations of the linked freight executable."""
import argparse
import hashlib
import subprocess
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'local'))
import link


def stage(work):
    src = work / 'src'
    src.mkdir()
    files = {
        'Call': HERE.parent / 'erasure/poll/Call.antt',
        'Continuations': HERE.parents[1] / 'semantics/src/Continuations.antt',
        'Orders': HERE / 'Freight.antt',
        'Coverage': HERE / 'FreightHistory.antt',
    }
    for folder, modules in [
            (HERE.parent / 'erasure/ownership', 'Reach Turn Search TurnsLinked'),
            (HERE, 'World Install Callback Return Replay Auto Closure CallTree AutoWorld Parse Protocol Monitor Cut FreightTrace FreightPrefix'),
            (HERE.parent / 'local', 'Walk Bindings Boundary Publication Reply Trace Steps Execution Forced Recorded Meter')]:
        for name in modules.split():
            files[name] = folder / (name + '.antt')
    with (src / 'Lib.antt').open('w') as lib:
        for name, path in files.items():
            text = path.read_text().replace('Rattle.', 'TreeBudget.').replace('Freight.', 'TreeBudget.')
            (src / (name + '.antt')).write_text(text)
            lib.write('pub mod ' + name + '\n')
    return src


def reject(work, src, theorems):
    path = src / 'Coverage.antt'
    original = path.read_text()
    bad = (HERE / 'FreightInvalid.antt.in').read_text()
    try:
        path.write_text('from std.List use ◌++◌\n' + original + '\n' + bad)
        result = link.placement.verdict(work, src, 'wrong', theorems)
        (work / 'wrong.log').write_text(result.stdout)
        if (not result.returncode or (work / 'wrong').exists()
                or result.stdout.count('error:') != 9
                or 'not in scope' in result.stdout or 'broke off' in result.stdout):
            raise ValueError('unexpected control result\n' + result.stdout[:2400])
    finally:
        path.write_text(original)
    print('PASS rejected three false order histories and six false counts')


def kernels(work, library, app):
    link.placement.kernels(work, goals=(), caches=[
        library.with_suffix('.contracts.cache'), library.with_suffix('.theorem.cache'),
        app.with_suffix('.theorem.cache')],
        coverage_goals=['start', 'found', 'calls', 'thread', 'memory', 'machine',
                        'correspondence', 'accounting', 'observed', 'inventory_layout', 'inventory',
                        'every_step', 'snapshots'],
        extra_goals=['TreeBudget.Cut.every', 'TreeBudget.FreightPrefix.every',
                     'TreeBudget.FreightPrefix.balance', 'TreeBudget.FreightPrefix.checked',
                     'TreeBudget.Recorded.run', 'TreeBudget.TurnsLinked.expand',
                     'TreeBudget.FreightTrace.totals', 'TreeBudget.FreightTrace.address_and_block',
                     'TreeBudget.FreightTrace.wrong_loan', 'TreeBudget.FreightTrace.inventory'])


def run(bundle, work, mutations=False, dual=False):
    if (bundle / 'app/src/freight.rt').read_bytes() != (HERE / 'freight.emitted.rt').read_bytes():
        raise ValueError('stale freight source')
    work.mkdir()
    src = stage(work)
    theorems = [bundle / 'resumable/resumable.theorem', bundle / 'app/app.theorem']
    result = link.placement.verdict(work, src, 'checked', theorems)
    (work / 'audit.log').write_text(result.stdout)
    if (result.returncode or link.AUDIT not in result.stdout.splitlines()
            or (work / 'checked.axioms').exists()
            or not (work / 'checked.cache/TreeBudget.Coverage.oantt').is_file()
            or (work / 'checked').read_bytes() != (bundle / 'checked/app').read_bytes()):
        raise ValueError(result.stdout)
    subprocess.run([work / 'checked'], timeout=10, check=True)
    for path in (*theorems, work / 'checked'):
        print(hashlib.sha256(path.read_bytes()).hexdigest(), path.name)
    print('PASS freight history and identical native executable')
    if mutations:
        reject(work, src, theorems)
    if dual:
        kernels(work, *theorems)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bundle', type=Path)
    parser.add_argument('work', type=Path)
    parser.add_argument('--mutations', action='store_true')
    parser.add_argument('--kernels', action='store_true')
    args = parser.parse_args()
    run(args.bundle.resolve(), args.work.resolve(), args.mutations, args.kernels)
