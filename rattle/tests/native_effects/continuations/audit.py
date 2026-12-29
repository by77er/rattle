#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Verify consistency of the recorded C0 inputs, executables and samples."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

import control
import samples


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def verify(root):
    manifest = json.loads((root/'reference.json').read_text())
    builds = json.loads((root/'builds.json').read_text())
    expected = {f'{stage}-{kind}' + suffix for stage in (4, 5)
                for kind in control.KINDS for suffix in ('', '-trace')}
    require(set(builds) == set(manifest['source_sha256']) == expected, 'missing control')
    require(manifest['flags']['workload'] == ['--opaque', '--repeats', str(control.REPEATS)],
            'wrong batch size')
    for name in sorted(expected):
        stage, kind, *trace = name.split('-')
        text = control.source(kind, int(stage), bool(trace))
        require(sha256(text.encode()).hexdigest() == manifest['source_sha256'][name],
                f'{name} source changed')
        build = builds[name]
        require(re.fullmatch('[0-9a-f]{64}', build['binary_sha256']) and build['bytes'] > 0,
                f'{name} binary')
        require(sum(a.startswith('reconcile-') for a in build['answer_names']) == 5,
                f'{name} caller')
    for stage in (4, 5):
        data = json.loads((root/f'samples-{stage}.json').read_text())
        require(data['workload'] == f'settlement-{stage}' and data['gate'] == 'baseline',
                'wrong workload')
        roles = {'reference': 'future', 'candidate': 'channel'}
        require(data['roles'] == roles and data['executable_sha256'] == {
            role: builds[f'{stage}-{kind}']['binary_sha256'] for role, kind in roles.items()},
            'timed executable mismatch')
        require(data['cpu'] in manifest['hardware']['affinity'], 'unavailable CPU')
        require(data['cases_per_process'] == control.REPEATS * len(control.study.CASES),
                'wrong case count')
        for i, run in enumerate(data['runs']):
            for j, pair in enumerate(run):
                require(pair['first'] == ('candidate' if (i+j) % 2 else 'reference'),
                        'wrong sample order')
                require(pair['reference_ns'] > 0 and pair['candidate_ns'] > 0, 'invalid timing')
        summary = samples.summarize(data['runs'], 'regression', data['cases_per_process'])
        summary.pop('decision')
        summary.pop('limit')
        require(summary == data['summary'] and not summary['short_samples'],
                'wrong summary or short sample')
        print(stage, summary)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    verify(parser.parse_args().folder)
