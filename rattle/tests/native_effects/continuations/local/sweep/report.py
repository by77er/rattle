#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check the saved observations and reproduce the timing table without a compiler."""
import argparse
import json
from pathlib import Path

from counts import validate
from timing import DEPTHS, MODES, GROUPS, HERE, check_trial


def summaries(directory, artifacts):
    pending = set(directory.glob('*.json'))
    cpus = set()
    for mode in MODES:
        for depth, initial in zip(DEPTHS, GROUPS[mode], strict=True):
            for attempt in range(3):
                groups = initial * (2 ** attempt)
                path = directory / f'{mode}-{depth}-{attempt}.json'
                trial = json.loads(path.read_text())
                pending.remove(path)
                cpus.add(trial['cpu'])
                result = check_trial(trial, mode, depth, groups, artifacts)
                if not result['short_samples']:
                    yield mode, depth, groups, result
                    break
            else:
                raise ValueError(f'{mode}-{depth}: no sufficiently long trial')
    if pending or len(cpus) != 1:
        raise ValueError('unexpected trial or CPU change')


def report(directory):
    counts = json.loads((directory / 'counts.json').read_text())
    validate(counts['rows'])
    print('| Path | Depth | Requests | Channel ns | Local ns | Paired ratio | 95% interval | Gate |')
    print('|---|---:|---:|---:|---:|---:|---:|---|')
    for mode, depth, groups, result in summaries(directory / 'raw', counts['artifacts']):
        elapsed = result['median_ns_per_case']
        low, high = result['ci95']
        print(f'| {mode} | {depth} | {groups * 3000:,} | {elapsed["reference"]:,.1f} | '
              f'{elapsed["candidate"]:,.1f} | {result["median_ratio"]:.3f} | '
              f'{low:.3f}–{high:.3f} | {result["decision"]} |')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path, nargs='?', default=HERE / 'results')
    report(parser.parse_args().directory)
