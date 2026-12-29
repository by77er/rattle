#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Ordinary settlement future with one suspension per attempt. Run from rattle/."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import study


def source(stage):
    if stage not in (4, 5):
        raise ValueError('the matched future requires the cancellation or refund stage')
    paths = ['domain/base', 'ordinary/gateway', 'ordinary/secondary', 'matched/checkout', 'matched/run']
    if stage == 5:
        paths.append('domain/refunds')
    return '\n'.join((study.HERE / (path + '.rt')).read_text() for path in paths)


def verify(stage):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        app = root/'app.rt'
        app.write_text(source(stage) + study.driver(stage, opaque=True))
        output = root/'out'
        subprocess.run([sys.executable, '-B', 'compiler/cli/scoped/check.py', '--core', '--native',
                        '-o', output, f'app={app}'], check=True,
                       env=dict(os.environ, RATTLE=str(Path('build/effects').absolute())))
        exe = output/'checked/app'
        subprocess.run([exe], check=True, timeout=30)
        return dict(stage=stage, source_sha256=study.digest(app), binary_sha256=study.digest(exe),
                    bytes=exe.stat().st_size, answers=len(study.answers(output/'app/app.theorem.cache')),
                    cases=len(study.CASES)*study.REPEATS)


if __name__ == '__main__':
    for stage in (4, 5):
        print(json.dumps(verify(stage)), flush=True)
