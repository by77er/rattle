# SPDX-License-Identifier: Apache-2.0
"""The consuming adapter cannot be certified with a borrowed field load."""
from pathlib import Path
import sys
import tempfile

from reject_route import expect_failure


def reject(bundle, work):
    proof = (bundle/'checked/Lib.antt').read_text()
    if proof.count(' : linked_capture true ') != 1:
        raise ValueError('missing consuming adapter equation')
    altered = proof.replace(' : linked_capture true ', ' : linked_capture false ')
    expect_failure(bundle, work, altered, 'Path (Option ℕ) none (some 0)')
    print('PASS rejected classifying a consuming capture as borrowed')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        reject(Path(sys.argv[1]), Path(tmp))
