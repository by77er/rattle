#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Compare fresh clients of a single preverified support library."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from time import perf_counter

import study

sys.path.insert(0, str(study.HERE.parents[2]/'compiler/cli/scoped'))
import check


def run(stage, kind, support, reference):
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp)
        source = path/'app.rt'
        source.write_text(study.source(kind, stage) + study.driver(stage, True))
        out = path/'out'
        suspend = kind == 'effects'
        start = perf_counter()
        check.check(out, [f'app={source}'], None, True, suspend=suspend, native=True,
                    _support=support if suspend else None)
        elapsed = round(perf_counter() - start, 4)
        exe = out/'checked/app'
        if (study.digest(source) != reference['source_sha256']
                or study.digest(exe) != reference['binary_sha256']
                or study.answers(out/'app/app.theorem.cache') != reference['answers']):
            raise ValueError(f'different build in {stage} {kind}')
        subprocess.run([exe], check=True, timeout=30)
        return elapsed


def measure(output, reference):
    if output.exists():
        raise ValueError('choose a fresh output')
    revision = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
    if subprocess.check_output(['git', 'status', '--porcelain']):
        raise ValueError('use a clean checkout')
    os.environ['RATTLE'] = str(Path('build/effects').absolute())
    baseline = json.loads(reference.read_text())
    if not baseline['complete'] or not baseline['opaque']:
        raise ValueError('expected a completed opaque run')

    def tools():
        return {name: study.digest(Path(name)) for name in baseline['tools']}

    result = dict(revision=revision, tools=tools(), stages=[])
    support = check.CheckedSupport()
    order = ['ordinary', 'async_control', 'effects']
    for stage in (4, 5):
        ref = baseline['stages'][stage-1]
        if not support.ready:
            result['warmup_seconds'] = run(stage, 'effects', support, ref['effects'])
            if not support.ready:
                raise ValueError('dependency was not saved')
        rows = {kind: dict(binary_sha256=ref[kind]['binary_sha256'], seconds=[]) for kind in order}
        result['stages'].append(dict(stage=stage, **rows))
        for iteration in range(3):
            for kind in order:
                print(stage, iteration + 1, kind, flush=True)
                rows[kind]['seconds'].append(run(stage, kind, support, ref[kind]))
                output.write_text(json.dumps(result, indent=2)+'\n')
            order = order[1:] + order[:1]
    if (revision != subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
            or subprocess.check_output(['git', 'status', '--porcelain']) or result['tools'] != tools()):
        raise ValueError('build inputs changed')
    result['complete'] = True
    output.write_text(json.dumps(result, indent=2)+'\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--reference', type=Path, default=study.HERE/'results/opaque-de0e0490d.json')
    args = parser.parse_args()
    measure(args.output, args.reference)
