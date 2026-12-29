# SPDX-License-Identifier: Apache-2.0
"""Reject an alias certificate with the wrong receiver or closure constructor."""
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'compiler/cli/requests'))
from tap import linux_logic


def reject(bundle, work):
    proof = (bundle/'checked/Lib.antt').read_text()
    first, second = [line for line in proof.splitlines() if line.startswith('pub captured_receiver_')]
    # Both closures have field zero. The field holds a different parameter
    # in each environment. Vary one side at a time with the MIR unchanged.
    left, expected = first.split(' ≡ ')
    _, other = second.split(' ≡ ')

    def closure_type(term):
        return re.search(r'\) (\d+) \d+ \d+ ≡ ', term)[1]

    wrong_key = left.replace(f' {closure_type(first)} ', f' {closure_type(second)} ')
    if expected == other or left == wrong_key:
        raise ValueError('expected distinct adapter types and lexical receivers')
    proof += f"""
pub wrong_receiver : {left.split(' : ')[1]} ≡ {other}
wrong_receiver = refl
pub wrong_constructor : {wrong_key.split(' : ')[1]} ≡ {expected}
wrong_constructor = refl
"""
    module = work/'Lib.antt'
    module.write_text(proof)
    output = work/'app'
    result = subprocess.run([os.environ.get('RATTLE', 'build/effects'), 'verdict',
                             '--threads', '2', '--crate-name', 'app', '--output', output,
                             '--antt', f'Lib.antt={module}', *linux_logic(),
                             'bazel-bin/library/core/core.theorem', bundle/'pair/pair.theorem',
                             bundle/'app/app.theorem'], stderr=subprocess.PIPE, text=True)
    if (not result.returncode or output.exists() or 'found 2 errors' not in result.stderr or
            'Path (Option ℕ) (some 1) (some 0)' not in result.stderr or
            'Path (Option ℕ) none (some 1)' not in result.stderr):
        raise RuntimeError('expected capture proof failures: ' + result.stderr[-1500:])
    print('PASS rejected swapped callback receiver and wrong closure constructor')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        reject(Path(sys.argv[1]), Path(tmp))
