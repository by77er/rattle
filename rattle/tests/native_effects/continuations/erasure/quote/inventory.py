#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Quote every coroutine of each selected native effects fixture.

The default inventory only reads and renders typed bodies. Pass --check
with fixture names to check compiler storage and lowering for a subset.
"""
import argparse
from pathlib import Path
import subprocess
import sys
import tempfile

import lang_link
from render import ROOT, bodies, collect, render
from stored import raw
from verify import make_input

SUITE = ROOT / 'tests/native_effects'
sys.path[:0] = [str(ROOT / 'compiler/cli/scoped'), str(SUITE / 'settlement')]
from combined import Program
import matched
import study


# Expected coroutine counts include generated handler blocks. The count is
# for a complete source file or an assembled application, never a function.
CASES = {
    'answers/main': 4, 'correspondence/layout': 3, 'correspondence/loans': 2,
    'correspondence/moved_poll': 4, 'correspondence/ordinary': 3,
    'disposal/main': 5, 'disposal/scopes': 1, 'importer/effects': 5,
    'multishot/main': 2, 'protocol/checkout': 2, 'readme/review': 4,
    'readme/scoped': 5, 'refinement/main': 5,
    'resumable/answers': 7, 'resumable/capture': 6, 'resumable/cleanup': 3,
    'resumable/forward': 4, 'resumable/gates': 7, 'resumable/generator': 2,
    'resumable/hygiene': 1, 'resumable/input': 1, 'resumable/instances': 3,
    'resumable/nested': 3, 'resumable/producer': 4, 'resumable/recursive': 2,
    'resumable/refund': 1, 'resumable/reservation': 1, 'resumable/search': 3,
    'resumable/task': 2, 'resumable/threaded': 1, 'resumable/transfer': 5,
    'scoped/mixed': 3, 'scoped/mixed_ordinary': 3,
    'settlement/async_control': 1, 'settlement/effects': 2, 'settlement/matched': 1,
    'workload/main': 4,
}


def source(case, crate):
    if case.startswith('settlement/'):
        kind = case.split('/')[1]
        text = matched.source(5) if kind == 'matched' else study.source(kind, 5)
        text += study.driver(5, False)
        return Program(text, crate).emit() if kind == 'effects' else text

    path = SUITE / (case + '.rt')
    text = path.read_text()
    if case == 'multishot/main':
        # Use the choices asserted in multishot/suite.py. This check starts
        # at the selected body and makes no claim about branch inference.
        for mode in ('shared', 'sequential', 'sequential', 'shared', 'sequential'):
            text = text.replace('infer let', mode + ' let', 1)
    if 'suspend effect' in text:
        text = Program(text, crate).emit()
    if case == 'resumable/transfer':
        text += subprocess.check_output([sys.executable, '-B', path.with_suffix('.py')], text=True)
    return text


def workload(work, repos):
    from lower import Program as Direct
    sys.path.insert(0, str(ROOT.parent / 'docs/effect-design/evidence/composable'))
    import measure as bench

    bench.snapshot(repos, work)
    # Only build the pinned libraries' interfaces. No application or
    # dependency theorems are built for the inventory.
    for package, crate in bench.CRATES.items():
        deps = bench.STD + ([work / 'async_core'] if package in ('kit', 'runtime') else [])
        bench.invoke('interface', crate, work / f'{crate}.rti', *bench.interfaces(deps),
                     '--codegen-output', work / f'{crate}.rtc', work / package / 'src/lib.rt')
    path = work / 'workload.rt'
    path.write_text(Direct((SUITE / 'workload/main.rt').read_text(), 'workload').emit())
    return collect(path, crate='workload', dependencies=[work / n for n in bench.CRATES.values()], std=True)


def inventory(work, cases, repos, check, headers):
    _, runtime = make_input(work)
    selected = []
    for case in cases:
        if case == 'workload/main':
            facts = workload(work, repos)
        else:
            crate = case.replace('/', '_')
            path = work / f'{crate}.rt'
            path.write_text(source(case, crate))
            std = case in ('resumable/threaded', 'resumable/recursive')
            facts = collect(path, crate=crate, dependencies=[runtime], std=std)
        rows = bodies(facts)
        if len(rows) != CASES[case]:
            raise ValueError(f'{case} expected {CASES[case]} coroutines, got {len(rows)}')
        render(facts)
        for body in rows:
            raw(body)
        print(f'{case} {len(rows)}', flush=True)
        selected.append(facts)
    print(f'PASS rendered {sum(CASES[c] for c in cases)} coroutines in {len(cases)} fixtures')
    if check:
        proof = work / 'proof'
        proof.mkdir()
        lang_link.check(proof, headers, False, False, facts=''.join(selected))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('cases', nargs='*')
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--headers', type=Path)
    parser.add_argument('--repos', type=Path, help='directory containing rattle-async and rattle-service')
    args = parser.parse_args()
    cases = args.cases or [case for case in CASES if args.repos or case != 'workload/main']
    if set(cases) - CASES.keys() or len(set(cases)) != len(cases):
        parser.error('expected distinct fixture names from CASES')
    if 'workload/main' in cases and not args.repos:
        parser.error('workload/main requires --repos')
    with tempfile.TemporaryDirectory() as tmp:
        inventory(Path(tmp), cases, args.repos, args.check, args.headers.resolve() if args.headers else None)
