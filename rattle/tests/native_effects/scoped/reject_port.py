# SPDX-License-Identifier: Apache-2.0
"""Try to certify the debit poll operand against the credit port."""
from pathlib import Path
import sys
import tempfile

from reject_route import expect_failure


def reject(bundle, work):
    proof = (bundle/'checked/Lib.antt').read_text()
    line, = (s for s in proof.splitlines() if s.startswith('pub port_operand_0 : poll_port '))
    if not line.endswith(' 1') or proof.count(' : poll_port ') != 3:
        raise ValueError('missing poll equations for collect')
    altered = proof.replace(line, line[:-1] + '0')
    expect_failure(bundle, work, altered, 'Path (Option ℕ) (some 1) (some 0)',
                   [bundle/'resumable/resumable.theorem'])
    print('PASS rejected credit port for the debit request')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        reject(Path(sys.argv[1]), Path(tmp))
