#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Replay the direct copy client and observe the read reply and put argument."""
import argparse
from pathlib import Path
import re
import shutil

from named import HERE, need, propose
from direct_link import stage, placement, AUDIT


def companion(work, bundle, source):
    return stage_store(work, 'NamedThread.antt.in', {
        'Witness': propose(source.read_text(), bundle),
        'Named': (HERE / 'Named.antt').read_text(),
    })


def stage_store(work, template, inputs):
    src = work / 'src'
    src.mkdir(parents=True)
    direct = (HERE / 'DirectThread.antt.in').read_text()
    head = direct.split('abbrev bytes :')[0]
    head = re.sub(r'^(from|use) TreeBudget\.(Witness|DirectRun|Service|Example) .*\n', '', head, flags=re.M)
    auto, search = (HERE / 'AutoService.antt.in').read_text().split('-- BEGIN search')
    imports, store = (HERE / template).read_text().split('-- BEGIN store')
    decode = direct[direct.index('abbrev decode :'):direct.index('abbrev receipts :')]
    clean = direct[direct.index('abbrev quiet :'):direct.index('abbrev cost :')]
    files = {
        **inputs,
        'ReplayTape': (HERE / 'ReplayTape.antt').read_text(),
        'Call': (HERE.parent / 'erasure/poll/Call.antt').read_text(),
        'Coverage': auto + imports + head + search + decode + clean + store,
    }
    return stage(src, files, search=True, readers=False)


def reject(work, src, theorem):
    src = shutil.copytree(src, work / "negative")
    target = src / "Coverage.antt"
    original = target.read_text()
    try:
        target.write_text(original + """
pub wrong_byte : elim (completed [] events) [ none ↦ [] | some cs ↦ receipts cs ] ≡
    [ (false, some (N.initial client).0), (true, none) ]
wrong_byte = refl

pub silent : Protocol.scan N.Signal (λ _. []) leaving [] (F.visible events) ≡ N.trace (N.initial client)
silent = refl

pub switched : reader.id ≡ writer.id
switched = refl

pub erased : TL.valid linked 4 (T.main linked) status A.end
erased = refl

pub wrong_address : Tape.prefix [ 0 ] addresses
wrong_address = (refl, tt)
""")
        result = placement.verdict(work, src, 'wrong', [theorem])
        log = result.stdout
        need(result.returncode and not (work / 'wrong').exists() and log.count('error:') == 5
             and not any(text in log for text in ('not in scope', 'broke off', "can't infer", 'Parse:')), log)
    finally:
        target.write_text(original)
    print('PASS rejected missing payload, silent entries, identical methods, empty plan and invalid address')


def kernels(work, src, theorem):
    goals = re.findall(r'^pub (\w+) :', (src / 'Coverage.antt').read_text(), re.M)
    need({'start', 'found', 'valid', 'thread', 'reads', 'memory', 'execution', 'idle', 'clean',
          'copy_id', 'transfer', 'returned_ok', 'recorded', 'protocol', 'scheduled', 'returned_path',
          'resumption'} == set(goals), 'incomplete transfer goals')
    extra = ['TreeBudget.Named.' + key for key in ('bindings', 'result', 'paused', 'copied_byte', 'recover')]
    placement.kernels(work, goals=(), coverage_goals=goals, extra_goals=extra,
                      caches=[theorem.with_suffix('.theorem.cache')])


def run(work, bundle, source, mutations, replay):
    src = companion(work, bundle, source)
    theorem = bundle / 'app/app.theorem'
    result = placement.verdict(work, src, 'checked', [theorem])
    need(result.returncode == 0 and AUDIT in result.stdout.splitlines()
         and not (work / 'checked.axioms').exists(), result.stdout)
    need((work / 'checked').read_bytes() == (bundle / 'checked/app').read_bytes(),
         'supplementary proof changed executable')
    print('PASS named linked transfer, unchanged executable')
    if mutations:
        reject(work, src, theorem)
    if replay:
        kernels(work, src, theorem)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bundle', type=Path)
    parser.add_argument('--source', type=Path, default=HERE.parents[1] / 'scoped/instances.rt')
    parser.add_argument('--work', required=True, type=Path)
    parser.add_argument('--mutations', action='store_true')
    parser.add_argument('--kernels', action='store_true')
    args = parser.parse_args()
    run(args.work, args.bundle, args.source, args.mutations, args.kernels)
