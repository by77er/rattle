#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check the direct row witness together with the native program and its calls."""
import argparse
from pathlib import Path
import re
import sys

import check
from check import HERE, need

sys.path.insert(0, str(HERE.parent / 'erasure'))
import placement
from tap import AUDIT


def companion(work, bundle, source_path=None):
    src = work / 'src'
    src.mkdir(parents=True)
    source = (source_path or HERE / 'nested.rt').read_text()
    program = check.lower.Program(source)
    observed = check.inventory(program)
    check.check_bundle(bundle, program, observed)
    files = {
        'Witness': check.witness(check.Parse(source).program(), observed),
        'Call': (HERE.parent / 'erasure/poll/Call.antt').read_text(),
        'Coverage': (HERE / 'DirectThread.antt.in').read_text(),
    }
    if source_path:
        before, rest = files['Coverage'].split('-- BEGIN manual path')
        _, after = rest.split('-- END manual path')
        imports, search = (HERE / 'AutoService.antt.in').read_text().split('-- BEGIN search')
        files['Coverage'] = imports + before + search + after
        for folder, names in [(HERE.parent / 'erasure/ownership', 'Reach Turn Search TurnsLinked'),
                              (HERE, 'Auto Closure AutoWorld')]:
            for name in names.split():
                files[name] = (folder / (name + '.antt')).read_text()
    for folder, names in [
            (HERE, 'Grammar Projection DirectRun Service Example Return Install Callback Parse Replay CallTree World StaticRun Protocol ScopedFold OneShot Ledger DirectAction DirectSteps ActionMixed'),
            (HERE.parent / 'local', 'Steps Trace Execution Forced Meter Publication Reply Boundary Bindings Walk'),
            (HERE.parents[1] / 'semantics/src', 'Trees Source Lower Budget Direct Suspension Mixed Continuations Observations')]:
        for name in names.split():
            files[name] = (folder / (name + '.antt')).read_text()
    for name, text in files.items():
        text = re.sub(r'\b(?:direct|Rattle|effects)\.', 'TreeBudget.', text)
        (src / (name + '.antt')).write_text(text)
    (src / 'Lib.antt').write_text(''.join('pub mod ' + name + '\n' for name in files))
    return src


def reject(work, src, theorem):
    proof = src / 'Coverage.antt'
    original = proof.read_text()
    manual = '''
-- These changes all preserve the last price of zero.
pub wrong_clock : checked linked clock [ ptr (pointer a) ] B.byte (byte 0) (load_bit a)
wrong_clock = ((refl, refl, refl), (refl, refl, refl))

pub wrong_price : checked linked read [ ptr (pointer d) ] B.byte (byte 0) (load_bit d)
wrong_price = ((refl, refl, refl), (refl, refl, refl))

pub swapped : checked linked quote (args a c) B.byte (byte 0) (quoting c a 1 0)
swapped = ((refl, refl, refl), (refl, refl, refl))

'''
    automatic = '''
-- Keep the source and the actual result. Erase the machine plan or
-- change what a completed method reports.
pub erased : TL.valid linked 4 (T.main linked) status A.end
erased = refl

pub wrong_result : decode status ≡ none
wrong_result = refl

pub wrong_replies : Protocol.scan ReadEvent entering (λ _ _. []) [] (F.visible events) ≡ expected_reads
wrong_replies = refl

pub short : length (W.accesses events) ≡ 0
short = refl

pub undercharge : Caller.quota + 1 ≡ allowance
undercharge = refl
'''
    manual += '''
pub short : length (W.accesses events) ≡ 11
short = refl

pub undercharge : (Direct.charge (Direct.label Service.ByteResult Service.ByteResult) (λ _. 1)
    (λ op n. (op.1, n + 1)) (λ _ _. 0)
    (L.lower Service.ByteResult Service.ByteResult (Service.body (Service.target witness)) (λ _. none)) 0) ≡ 7
undercharge = refl

'''
    auto = 'pub found :' in original
    proof.write_text(original + (automatic if auto else manual) + '''
-- Keep every returned value. Only the publication labels change.
abbrev mislabeled : Invocation → List ReadEvent
mislabeled (call k _ _) = record_read k (λ _. issued "price")

pub wrong_key : Protocol.scan ReadEvent mislabeled leaving [] (F.visible events) ≡ expected_reads
wrong_key = refl

pub silent_entries : Protocol.scan ReadEvent (λ _. []) leaving [] (F.visible events) ≡ expected_reads
silent_entries = refl
''')
    try:
        result = placement.verdict(work, src, 'wrong', [theorem])
        log = result.stdout
        need(result.returncode and not (work / 'wrong').exists() and log.count('error:') == 7
             and not any(text in log for text in ('not in scope', 'broke off', "can't infer", 'Parse:')),
             'expected seven rejected claims\n' + log)
    finally:
        proof.write_text(original)
    if auto:
        print('PASS rejected empty plan, wrong result, missing replies, missing accesses, wrong quota and two publication errors')
        return
    print('PASS rejected wrong clock, wrong price, swapped pointers, missing access, undercharge and two publication errors')


def kernels(work, src, theorem):
    goals = re.findall(r'^pub (\w+) :', (src / 'Coverage.antt').read_text(), re.M)
    need({'thread', 'memory', 'execution', 'accounting', 'correspondence', 'all_paths', 'every_return', 'budget', 'reserved', 'deliver', 'protocol', 'trace_prefix', 'trace_complete', 'action_protocol', 'action_prefix', 'action_returns', 'action_dispatch', 'cursor_prefix', 'cursor_return', 'cursor_cost', 'cursor_meter', 'cursor_continuation'} <= set(goals),
         'incomplete direct execution goals')
    placement.kernels(work, goals=(), coverage_goals=goals, caches=[theorem.with_suffix('.theorem.cache')])


def run(work, bundle, replay, mutations, source=None):
    src = companion(work, bundle, source)
    theorem = bundle / 'app/app.theorem'
    result = placement.verdict(work, src, 'checked', [theorem])
    need(result.returncode == 0 and AUDIT in result.stdout.splitlines()
         and not (work / 'checked.axioms').exists(), result.stdout)
    need((work / 'checked').read_bytes() == (bundle / 'checked/app').read_bytes(),
         'supplementary proof changed executable')
    print('PASS direct witness and native verdict, unchanged executable', flush=True)
    if replay:
        kernels(work, src, theorem)
    if mutations:
        reject(work, src, theorem)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bundle', type=Path)
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--source', type=Path, help='recover a clock/price execution from linked functions')
    parser.add_argument('--kernels', action='store_true')
    parser.add_argument('--mutations', action='store_true')
    args = parser.parse_args()
    run(args.work, args.bundle, args.kernels, args.mutations, args.source)
