#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Matched timing rows. Keep the same number of requests in each burst-length bucket."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

from build import DEPTHS, MODES, HERE
sys.path.insert(0, str(HERE.parents[1]))
import samples

# One group issues 1000 singletons, 100 ten-request bursts, and one
# thousand-request burst. Start from pilots on the same development build.
GROUPS = {
    'reply': (200, 60, 15),
    'refusal': (220, 75, 20),
    'forward': (200, 40, 8),
    'external': (10, 8, 4),
}


def check_trial(trial, mode, depth, groups, artifacts):
    key = f'{mode}-{depth}'
    cases = groups * 3000
    gate = 'regression' if mode == 'external' else 'dispatch'
    required = dict(workload=key, gate=gate, cases_per_process=cases, warmup_pairs_per_run=1,
                    args=list(map(str, [MODES.index(mode), depth, 0, groups])),
                    executable_sha256=dict(reference=artifacts['channel'], candidate=artifacts['local']),
                    stdout_sha256=sha256(b'').hexdigest(), stderr_sha256=sha256(b'').hexdigest())
    for field, value in required.items():
        if trial[field] != value:
            raise ValueError(f'{key}: changed {field}')
    runs = trial['runs']
    if [len(r) for r in runs] != [10, 10, 10]:
        raise ValueError(f'{key}: missing pairs')
    for r, run in enumerate(runs):
        for i, pair in enumerate(run):
            if pair['first'] != ('candidate' if (i + r) % 2 else 'reference'):
                raise ValueError(f'{key}: changed order')
    result = samples.summarize(runs, gate, cases)
    if trial['summary'] != result:
        raise ValueError(f'{key}: changed summary')
    return result


def measure(directory, output, cpu):
    output.mkdir(parents=True, exist_ok=True)
    artifacts = {name: samples.executable_hash(directory / name) for name in ('channel', 'local')}
    for mode, workload in enumerate(MODES):
        for depth, initial in zip(DEPTHS, GROUPS[workload], strict=True):
            groups = initial
            key = f'{workload}-{depth}'
            gate = 'regression' if workload == 'external' else 'dispatch'
            for attempt in range(3):
                path = output / f'{key}-{attempt}.json'
                if path.exists():
                    row = json.loads(path.read_text())
                    if row['cpu'] != cpu:
                        raise ValueError(f'changed CPU for {key}')
                else:
                    row = samples.measure(directory / 'channel', directory / 'local',
                                          workload=key, gate=gate, cases=groups * 3000,
                                          cpu=cpu, args=list(map(str, [mode, depth, 0, groups])))
                    with path.open('x') as file:
                        json.dump(row, file, separators=(',', ':'))
                        file.write('\n')
                summary = check_trial(row, workload, depth, groups, artifacts)
                print(key, groups, summary, flush=True)
                if not summary['short_samples']:
                    break
                # Retain all short trials. Repeat the entire row, never
                # replace selected samples or retry a slow ratio.
                groups *= 2
            else:
                raise ValueError(f'under-length batches for {key}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--cpu', type=int, required=True)
    args = parser.parse_args()
    measure(args.directory, args.output, args.cpu)
