#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check settlement study records against the sources and render the comparison."""
from collections import Counter
from hashlib import sha256
import json
import re
from statistics import median

import study

RESULTS = study.HERE / 'results'
FIXED = RESULTS / 'fixed-6482b5781.json'
OPAQUE = RESULTS / 'opaque-de0e0490d.json'
BATCH = RESULTS / 'batch-56ced5b23.json'
WARM = RESULTS / 'prebuilt-d5dc85d4b.json'
CONTENT = RESULTS / 'answers-de0e0490d.json'


def check(ok, context):
    if not ok:
        raise ValueError(context)


def validate(data, opaque, *, repeats=study.REPEATS, rounds=3):
    check(data['complete'] and data.get('opaque', False) is opaque, 'unfinished or wrong workload')
    check(data['cases'] == list(map(list, study.CASES)) and data['repeats'] == repeats,
          'workload changed')
    check(data['rounds'] == rounds and data['samples'] == 20, 'sample counts')
    check(len(data['stages']) == len(study.STAGES), 'missing stage')
    downstream = None
    previous = {}
    rows = []
    for i, stage in enumerate(data['stages'], 1):
        kinds = ['ordinary', 'effects']
        if opaque and i >= 4:
            kinds.append('async_control')
        check(stage['stage'] == i and stage['change'] == study.STAGES[i-1], 'stage order')
        check(set(stage) == {'stage', 'change', *kinds}, 'variant coverage')
        for kind in kinds:
            row = stage[kind]
            context = f'{i} {kind}'
            src = study.source(kind, i)
            full = src + study.driver(i, opaque, repeats)
            check(sha256(full.encode()).hexdigest() == row['source_sha256'], context + ' source')
            before = study.source(kind, i-1) if i > 1 else ''
            delta = study.changes(before, src)
            check(delta == row['delta'], context + ' edits')
            names = Counter(row['answers'])
            caller = sorted(n for n in names.elements() if n.startswith('reconcile-'))
            if downstream is None:
                downstream = caller
            check(caller == downstream and len(caller) == 5, context + ' caller')
            old = previous.get(kind, Counter())
            previous[kind] = names
            if i == 3 and kind == 'ordinary':
                previous['async_control'] = names
            times = [t['native verdict passed'] for t in row['times']]
            typing = [t['app: theorem and typing passed'] for t in row['times']]
            for t, app, total in zip(row['times'], typing, times):
                support = t.get('resumable: theorem and typing passed', 0)
                check((support > 0) == (kind == 'effects' and i >= 4)
                      and 0 <= support < app < total, context + ' milestones')
            check(row['bytes'] > 0 and re.fullmatch('[0-9a-f]{64}', row['binary_sha256']),
                  context + ' executable')
            runs = row['runtime_ns']
            check(len(times) == rounds and len(runs) == 20 and min(times + runs) > 0,
                  context + ' samples')
            ns = round(median(runs) / (repeats * len(study.CASES)), 2)
            check(ns == row['median_ns_per_case'] and median(times) == row['median_verdict_seconds'],
                  context + ' median')
            label = {'ordinary': 'Explicit', 'effects': 'Effects', 'async_control': 'Future'}[kind]
            rows.append(f"| {i} | {label} | {delta['lines']} | +{delta['added']}/−{delta['removed']} "
                        f"| +{delta['added_contracts']}/−{delta['removed_contracts']} "
                        f"| {sum(names.values())} (+{sum((names-old).values())}/−{sum((old-names).values())}) "
                        f"| {median(typing):.2f} | {median(times):.2f} | {ns:.2f} | {row['bytes']:,} |")
    return '\n'.join(rows)


def runtime(data):
    rows = []
    for stage in data['stages']:
        values = []
        baseline = stage['ordinary']['median_ns_per_case']
        for kind in ('ordinary', 'effects', 'async_control'):
            if kind not in stage:
                values.append('—')
                continue
            times = sorted(t / (len(study.CASES) * data['repeats']) for t in stage[kind]['runtime_ns'])
            center = stage[kind]['median_ns_per_case']
            values.append(f'{center:.2f} ({times[0]:.2f}–{times[-1]:.2f})')
        ratio = stage['effects']['median_ns_per_case'] / baseline
        rows.append(f"| {stage['stage']} | " + ' | '.join(values) + f' | {ratio:.2f}× |')
    return '\n'.join(rows)


def prebuilt(data, baseline):
    check(data['complete'] and data['revision'].startswith('d5dc85d4b')
          and data['tools'] == baseline['tools'] and data['warmup_seconds'] > 0, 'prebuilt inputs')
    rows = []
    for stage, ref in zip(data['stages'], baseline['stages'][3:], strict=True):
        check(stage['stage'] == ref['stage'], 'prebuilt stage')
        values = []
        for kind in ('ordinary', 'async_control', 'effects'):
            times = stage[kind]['seconds']
            check(stage[kind]['binary_sha256'] == ref[kind]['binary_sha256']
                  and len(times) == 3 and min(times) > 0, 'prebuilt verdict')
            values.append(f'{median(times):.2f} ({min(times):.2f}–{max(times):.2f})')
        rows.append(f"| {stage['stage']} | " + ' | '.join(values) + ' |')
    return '\n'.join(rows)


def changes(data, baseline):
    check(data['complete'] and data['kernel'] == 'new', 'answer recheck')
    previous = {}
    rows = []
    for stage, ref in zip(data['stages'], baseline['stages'], strict=True):
        check(set(stage) == set(ref) - {'stage', 'change'}, 'incomplete answer coverage')
        for kind in ('ordinary', 'effects', 'async_control'):
            if kind not in stage:
                continue
            current = stage[kind]['answers']
            check(sorted(current) == ref[kind]['answers']
                  and stage[kind]['binary_sha256'] == ref[kind]['binary_sha256'], 'wrong answer set')
            for digest in current.values():
                check(re.fullmatch('[a-f0-9]{64}', digest), 'invalid digest')
            if kind in previous:
                old = previous[kind]
                shared = old.keys() & current.keys()
                changed = {n for n in shared if old[n] != current[n]}
                caller = sum(n.startswith('reconcile-') for n in changed)
                label = {'ordinary': 'Explicit', 'effects': 'Effects', 'async_control': 'Future'}[kind]
                rows.append(f"| {ref['stage']} | {label} | {len(shared)} | {len(changed)} | {caller} |")
            previous[kind] = current
            if ref['stage'] == 3 and kind == 'ordinary':
                previous['async_control'] = current
    return '\n'.join(rows)


def main():
    fixed, opaque = [json.loads(path.read_text()) for path in (FIXED, OPAQUE)]
    check(fixed['tools'] == opaque['tools'], 'different tools')
    for path, data in [(FIXED, fixed), (OPAQUE, opaque)]:
        check(data['revision'].startswith(path.stem.split('-')[1]), 'revision')
    validate(fixed, False)
    table = validate(opaque, True)
    print(table)
    document = (study.HERE / 'COMPARISON.md').read_text()
    check(table in document, 'stale comparison table')
    batch = json.loads(BATCH.read_text())
    check(batch['tools'] == opaque['tools'] and batch['revision'].startswith('56ced5b23'),
          'wrong batch run')
    validate(batch, True, repeats=1048576, rounds=1)
    for large, small in zip(batch['stages'], opaque['stages'], strict=True):
        for kind in set(large) - {'stage', 'change'}:
            check(large[kind]['answers'] == small[kind]['answers'], 'different obligations')
    timing = runtime(batch)
    print(timing)
    check(timing in document, 'stale runtime table')
    for path, render in ((WARM, prebuilt), (CONTENT, changes)):
        table = render(json.loads(path.read_text()), opaque)
        print(table)
        check(table in document, f'stale {path.name} table')


if __name__ == '__main__':
    main()
