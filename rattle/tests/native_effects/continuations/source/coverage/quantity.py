#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Require a normal return and payload log 12 on both quantity translations."""
from inventory import HERE, ROOT, combined, headers, need
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(ROOT / 'compiler/cli/requests'))
from tap import linux_logic


def run(runtime, work):
    compiler = os.environ.get('RATTLE', 'build/effects')
    core = ROOT / 'bazel-bin/library/core/core'
    logic = (ROOT / 'compiler/cli/requests/tests/logic.args').read_text().splitlines()
    source = (HERE / 'quantity.rt').read_text()
    for label, backend in [('coroutine', combined.Program), ('local', combined.LocalProgram)]:
        folder = work / label
        folder.mkdir()
        src = folder / 'app.rt'
        src.write_text(backend(source).emit())
        binary = folder / 'app'
        theorem = binary.with_suffix('.theorem')
        common = ['--threads', '1', '--crate-name', 'app']
        deps = [core, runtime]
        args = [word for base in deps for word in
                (*headers(base), '--contracts', base.with_suffix('.contracts'))]
        subprocess.run([compiler, 'theorem', *common, '--library-crates', 'core', *logic, *args,
                        '--untracked', '--output', theorem, '--antt', 'Lib.antt=effects/proofs/Lib.antt',
                        src], cwd=ROOT, check=True)
        subprocess.run([compiler, 'verdict', *common, *linux_logic(), '--output', binary,
                        *(base.with_suffix('.theorem') for base in deps), theorem], cwd=ROOT, check=True)
        need(not binary.with_suffix('.axioms').exists(), 'conditional verdict')
        subprocess.run([binary], timeout=10, check=True)
        for path in (src, theorem, binary):
            print(hashlib.sha256(path.read_bytes()).hexdigest(), label, path.name)
        print(label, 'exit 0, payloads 1 then 2')


if __name__ == '__main__':
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument('runtime', type=Path, help='stem of a matching checked resumable library')
    with tempfile.TemporaryDirectory() as tmp:
        run(args.parse_args().runtime.resolve(), Path(tmp))
