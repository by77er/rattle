# SPDX-License-Identifier: Apache-2.0
"""Keep the program fixed and misroute the first argument of reverse()."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'compiler/cli/requests'))
from routeproof import checks
from tap import linux_logic


def reject(bundle, work):
    proof = (bundle/'checked/Lib.antt').read_text()
    routes = json.loads((bundle/'routes.json').read_text())
    original = checks(routes)
    left, right = [r for r in routes if r['function'] == 'reverse']
    if not original or proof.count(original) != 1 or left['receiver'] == right['receiver']:
        raise ValueError('missing distinct forwarding evidence')
    left['receiver'] = right['receiver']
    module = work/'Lib.antt'
    module.write_text(proof.replace(original, checks(routes)))
    binary = work/'app'
    result = subprocess.run([os.environ.get('RATTLE', 'build/effects'), 'verdict',
                             '--threads', '2', '--crate-name', 'app', '--output', binary,
                             '--antt', f'Lib.antt={module}', *linux_logic(),
                             'bazel-bin/library/core/core.theorem', bundle/'app/app.theorem'],
                            stderr=subprocess.PIPE, text=True)
    if not result.returncode or binary.exists() or 'Path (Option ℕ) (some 1) (some 0)' not in result.stderr:
        raise RuntimeError('expected invalid forwarding certificate: ' + result.stderr[-1200:])
    print('PASS rejected sibling receiver in the forwarding certificate')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        reject(Path(sys.argv[1]), Path(tmp))
