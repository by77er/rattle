#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check the swapping and double forwarding in scoped/forward.rt."""
import argparse
import json
from pathlib import Path
import re
import shutil
import sys

from named_link import HERE, stage_store, need, placement, AUDIT
from check import check_bundle, lower

SEMANTICS = HERE.parents[1] / 'semantics'
sys.path.insert(0, str(SEMANTICS))
from route import Audit, certificate


def witness(source, code, edges):
    a, b = re.findall(r'Count { value: ([0-9]+) }', source)
    return """
from TreeBudget.Grammar use octet
use TreeBudget.Swap as S
use TreeBudget.SwapText as Text
from std.Option use some, none
""" + certificate(edges) + f"""

abbrev pub seed : S.State
seed = ({a}, {b})

abbrev pub output : List S.Reply × S.State
output = elim (S.run (S.declared operands) seed) [ none ↦ ([], seed) | some out ↦ out ]

pub syntax : Text.Checked
    {json.dumps(source)}
    {json.dumps(code)}
    operands seed output.0 output.1
syntax = Text.checked (octet {a} refl) (octet {b} refl) output.0 output.1 refl
"""


def companion(work, bundle, source_path):
    source = source_path.read_bytes().decode('ascii')
    p = lower.Program(source)
    code = p.emit()
    check_bundle(bundle, p, dict(code=code, routes=p.routes))
    audit = Audit()
    audit.check('app', source, code, p.summary())
    need(len(audit.edges) == 12, 'expected all counter receivers')
    return stage_store(work, 'CounterThread.antt.in', {
        'Witness': witness(source, code, audit.edges),
        'SwapText': (HERE / 'SwapText.antt').read_text(),
        'Routes': (SEMANTICS / 'src/Routes.antt').read_text(),
        'Swap': (HERE / 'Swap.antt').read_text(),
        'Counter': (HERE / 'Counter.antt').read_text(),
    })


def reject(work, src, theorem):
    bad = shutil.copytree(src, work / 'negative')
    with (bad / 'Coverage.antt').open('a') as f:
        f.write("""
-- Each control leaves the binary and its final status alone.
abbrev opposite : List Swap.Reply → List (List Value × Value)
opposite [] = []
opposite ((n, by, v) ∷ xs) =
    ([ cond (eqb n 1) right left, byte by ], byte v) ∷ opposite xs

pub reversed : receipts transcript ≡ opposite expected
reversed = refl

abbrev cross : List (List Value × Value) → List (List Value × Value)
cross ((a, v) ∷ (b, w) ∷ xs) = (a, w) ∷ (b, v) ∷ xs
cross _ = []

pub crossed : receipts transcript ≡ cross (render expected)
crossed = refl

pub absent : Protocol.scan Signal (λ _. []) leaving [] (F.visible events) ≡ signals (render expected)
absent = refl

pub combined : left ≡ right
combined = refl

pub stale : Swap.run (Swap.declared Input.operands) Input.seed ≡ some (expected, Input.seed)
stale = refl

pub unpaid : written (Counter.timeline advance.id events) ≡ updates expected
unpaid = refl
""")
    result = placement.verdict(work, bad, 'wrong', [theorem])
    log = result.stdout
    need(result.returncode and not (work / 'wrong').exists() and log.count('error:') == 6
         and not any(text in log for text in ('not in scope', 'broke off', "can't infer", 'Parse:')), log)
    print('PASS rejected receiver swap, crossed replies, silent calls, aliased slots, stale value and missing writes')


def kernels(work, src, theorem):
    goals = re.findall(r'^pub (\w+) :', (src / 'Coverage.antt').read_text(), re.M)
    need({'start', 'found', 'valid', 'thread', 'reads', 'memory', 'execution', 'idle', 'clean',
          'pair_id', 'same_method', 'separate', 'result', 'preserve', 'transfer', 'mutations',
          'returned_ok', 'recorded', 'scheduled', 'returned_path', 'protocol', 'prefix', 'finished'}
         == set(goals), 'incomplete counter goals')
    placement.kernels(work, goals=(), coverage_goals=goals,
                      extra_goals=['TreeBudget.Witness.syntax', 'TreeBudget.Witness.installed', 'TreeBudget.Swap.preserves'],
                      caches=[theorem.with_suffix('.theorem.cache')])


def run(work, bundle, source, mutations, replay):
    src = companion(work, bundle, source)
    theorem = bundle / 'app/app.theorem'
    result = placement.verdict(work, src, 'checked', [theorem])
    need(result.returncode == 0 and AUDIT in result.stdout.splitlines()
         and not (work / 'checked.axioms').exists(), result.stdout)
    need((work / 'checked').read_bytes() == (bundle / 'checked/app').read_bytes(),
         'supplementary proof changed executable')
    print('PASS linked counter transfer, unchanged executable')
    if mutations:
        reject(work, src, theorem)
    if replay:
        kernels(work, src, theorem)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bundle', type=Path)
    parser.add_argument('--source', type=Path, default=HERE.parents[1] / 'scoped/forward.rt')
    parser.add_argument('--work', required=True, type=Path)
    parser.add_argument('--mutations', action='store_true')
    parser.add_argument('--kernels', action='store_true')
    args = parser.parse_args()
    run(args.work, args.bundle, args.source, args.mutations, args.kernels)
