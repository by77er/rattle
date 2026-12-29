#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Can a downstream caller keep its original one-attempt guarantee?"""
from pathlib import Path
import subprocess
import sys
import tempfile

import study


def check(kind, stage, caller):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        src = root / 'app.rt'
        src.write_text(study.source(kind, stage) + caller)
        result = subprocess.run(
            [sys.executable, '-B', 'compiler/cli/scoped/check.py', '--core',
             '-o', root / 'out', f'app={src}'],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if stage == 2:
        ok = result.returncode == 0 and 'app: theorem and typing passed' in result.stdout
    else:
        ok = (result.returncode != 0 and 'error: `reconcile` has goals' in result.stdout
              and 'attempts ≤ 1' in result.stdout)
    if not ok:
        raise RuntimeError(f'{kind} stage {stage}: unexpected verdict\n{result.stdout}')
    print(kind, study.STAGES[stage-1], 'proved' if stage == 2 else 'rejected', flush=True)


if __name__ == '__main__':
    caller = (study.HERE / 'consumer.rt').read_text()
    if caller.count('result.attempts ≤ 3') != 1:
        raise ValueError('expected the common three-attempt contract')
    caller = caller.replace('result.attempts ≤ 3', 'result.attempts ≤ 1')
    for kind in study.FILES:
        for stage in (2, 3):
            check(kind, stage, caller)
