#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Audit the channel-only before and after timings against both C0 manifests."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import audit
import control
import samples
from audit import require


def read(path):
    return json.loads(path.read_text())


def validate():
    old = HERE.parent / 'a223f9ddd'
    audit.verify(HERE)
    before, after = [read(folder / 'reference.json') for folder in (old, HERE)]
    require(before['revision'].startswith(old.name) and after['revision'].startswith(HERE.name),
            'wrong reference revisions')
    for key in ('flags', 'artifact_sha256', 'proof_caches', 'source_sha256', 'library_revisions'):
        require(before[key] == after[key], f'{key} changed')
    require(before['tool_sha256']['effects'] == after['tool_sha256']['effects'],
            'compiler changed')
    builds = [read(folder / 'builds.json') for folder in (old, HERE)]
    for stage in (4, 5):
        name = f'{stage}-channel'
        data = read(HERE / f'terminal-{stage}.json')
        require(data['workload'] == f'terminal-{stage}' and data['gate'] == 'regression',
                'wrong timing comparison')
        hashes = {role: record[name]['binary_sha256']
                  for role, record in zip(('reference', 'candidate'), builds)}
        require(data['executable_sha256'] == hashes, 'wrong binaries')
        require(data['cpu'] in after['hardware']['affinity'], 'unavailable CPU')
        require(data['cases_per_process'] == control.REPEATS * len(control.study.CASES),
                'wrong case count')
        for i, run in enumerate(data['runs']):
            for j, pair in enumerate(run):
                require(pair['first'] == ('candidate' if (i+j) % 2 else 'reference'),
                        'wrong sample order')
        summary = samples.summarize(data['runs'], data['gate'], data['cases_per_process'])
        require(data['summary'] == summary and not summary['short_samples'], 'invalid summary')
        print(data['workload'], summary)


if __name__ == '__main__':
    validate()
