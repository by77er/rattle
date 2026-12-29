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
    expect_failure(bundle, work, proof.replace(original, checks(routes)), 'Path (Option ℕ) (some 1) (some 0)')
    print('PASS rejected sibling receiver in the forwarding certificate')

    # Leave both projections intact and point the linking equation at
    # the other operand of the same call.
    line = next(line for line in proof.splitlines() if line.startswith('pub linked_receiver_2 :'))
    altered = line.replace(') 0 0 ≡ receiver_lookup', ') 0 1 ≡ receiver_lookup')
    if line == altered:
        raise ValueError('missing first argument link')
    expect_failure(bundle, work, proof.replace(line, altered), 'Path (Option ℕ) (some 0) (some 1)')
    print('PASS rejected wrong call operand in the lexical-to-MIR equation')

    # Select the sibling's local in the lookup, keeping the actual
    # argument at the first call to reverse unchanged.
    line = next(line for line in proof.splitlines() if line.startswith('pub linked_receiver_6 :'))
    altered = line.replace('scope_local 0 5 ∷ scope_local 1 6', 'scope_local 0 6 ∷ scope_local 1 5')
    if line == altered:
        raise ValueError('missing linked lexical installation')
    expect_failure(bundle, work, proof.replace(line, altered), 'Path (Option ℕ) (some 5) (some 6)')
    print('PASS rejected swapped local installations in linked lookup')

    # The call itself still passes the same two locals. Only their incoming
    # assignments differ. Erasing assignment edges would miss this change.
    pair = 'local_flow 5 0 ∷ local_flow 4 1 ∷ named_call'
    if proof.count(pair) != 1:
        raise ValueError('missing reborrows in reverse')
    expect_failure(bundle, work, proof.replace(pair, 'local_flow 5 1 ∷ local_flow 4 0 ∷ named_call'),
                   'linked_calls (executable_program.functions')
    print('PASS rejected swapped reborrows with unchanged call arguments')


def expect_failure(bundle, work, altered, expected, dependencies=()):
    module = work/'Lib.antt'
    module.write_text(altered)
    binary = work/'app'
    result = subprocess.run([os.environ.get('RATTLE', 'build/effects'), 'verdict',
                             '--threads', '2', '--crate-name', 'app', '--output', binary,
                             '--antt', f'Lib.antt={module}', *linux_logic(),
                             'bazel-bin/library/core/core.theorem', *dependencies, bundle/'app/app.theorem'],
                            stderr=subprocess.PIPE, text=True)
    if not result.returncode or binary.exists() or expected not in result.stderr:
        raise RuntimeError('expected invalid forwarding certificate: ' + result.stderr[-1200:])


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        reject(Path(sys.argv[1]), Path(tmp))
