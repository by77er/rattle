#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Try false execution claims alongside an accepted client verdict."""
import argparse
from pathlib import Path
import shutil
import tempfile

from link import placement

CLAIMS = '''
-- The same trace cannot implement an otherwise identical handler returning 40.
pub different_source : O.matches (STest.derived false (STest.one 40) refl) frame events
different_source = refl

-- A second use of the same frame cannot be hidden by the exit status.
pub twice : O.matches checked frame (events ++ events)
twice = refl

-- The second publication would consume another unit of the source budget.
pub over_budget : O.refines checked (events ++ events)
over_budget = refl

-- Swap two well-formed addresses in the capture stores and loads.
pub reversed : World.script action_bytes wrapper_bytes ≡ World.script wrapper_bytes action_bytes
reversed = refl

-- The handler's frame and the wrapper's frame have different provenance.
pub aliases : base ≡ caller
aliases = refl
'''


def check(work, compiled, provider, client):
    src = work/'src'
    if (compiled/'checked').read_bytes() != client.read_bytes():
        raise ValueError('need the accepted verdict for this application')
    shutil.copytree(compiled/'src', src)
    proof = src/'Coverage.antt'
    proof.write_text('use TreeBudget.StackSource as STest\nfrom std.List use ◌++◌\n'
                     + proof.read_text() + CLAIMS)
    result = placement.verdict(work, src, 'rejected',
                               [p.with_suffix('.theorem') for p in (provider, client)])
    log = result.stdout
    markers = ('O.matches (STest.derived', 'events ++ events', 'World.script wrapper_bytes action_bytes',
               'base ≡ caller', 'O.refines checked (events ++ events)')
    if (result.returncode == 0 or (work/'rejected').exists()
            or log.count('error:') != len(markers) or any(s not in log for s in markers)):
        raise ValueError('unexpected mutation diagnostics\n' + log)
    print('PASS rejected changed source, duplicate request trace, excess charge, swapped captures and aliased addresses')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('compiled', type=Path)
    parser.add_argument('provider', type=Path)
    parser.add_argument('client', type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp), args.compiled, args.provider, args.client)
