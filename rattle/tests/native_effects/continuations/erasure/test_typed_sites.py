# SPDX-License-Identifier: Apache-2.0
"""Run with SCOPED_BUNDLE pointing to the cross-crate example's checked output.

REQUEST_EXTRACTOR and TYPED_QUOTE override the two compiler projection tools.
The test reuses the runtime interface only. It does not link an executable.
"""
from copy import deepcopy
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import bundle
import typed_sites
from render import bodies

sys.path.insert(0, str(bundle.ROOT/'compiler/cli/scoped'))
import combined
import resolution
import source_inventory


SOURCE = """suspend effect E { fn get(a: u16) -> u8; fn check(a: u8) -> bool; }
instance Debit: E;
instance Credit: E;
fn get() -> bool {
    let x = perform Debit.get(1);
    let y = perform Credit.get(2);
    perform Debit.check(y)
}
fn main() -> u8 { 0 }
"""


class TypedRequests(unittest.TestCase):
    @unittest.skipUnless(os.environ.get('SCOPED_BUNDLE'), 'requires a checked runtime')
    def test_direct(self):
        root = bundle.ROOT
        runtime = Path(os.environ['SCOPED_BUNDLE']).resolve()/'resumable/resumable'
        methods = typed_sites.runtime(bodies(bundle.collect(root/'effects/resumable/src/lib.rt', crate='resumable')))
        args = ['--threads', '1', '--crate-name', 'app', '--library-crates', 'core']
        for base in (root/'bazel-bin/library/core/core', runtime):
            args.extend(['--interface', base.with_suffix('.rti'), '--codegen-interface', base.with_suffix('.rtc')])
        program = combined.Program(SOURCE)
        inventory = source_inventory.inventory([program])['crates']['app']
        tool = os.environ.get('REQUEST_EXTRACTOR', resolution.EXTRACTOR)
        with tempfile.TemporaryDirectory() as tmp, patch.object(resolution, 'EXTRACTOR', tool):
            source = Path(tmp)/'app.rt'
            source.write_text(program.code)
            resolution.extract(root, args, source, source.with_suffix('.ir'), coroutines=True)
            census = source.with_suffix('.frames')
            records = bundle.frame_binding.frames(census.read_text())
            quote = bundle.collect(source, dependencies=[runtime])
            bundle.census_ids(quote, census)
        rows, = bodies(quote)
        typed_sites.check([rows], records, inventory, methods)

        # Both get calls specialize Port<u16,u8>. Switching the typed
        # parameter leaves every type, request span and label intact.
        arguments = [p for p in rows['place'] if p[1] == 'deref']
        arguments[0][2], arguments[1][2] = arguments[1][2], arguments[0][2]
        with self.assertRaisesRegex(ValueError, 'wrong port parameter'):
            typed_sites.check([rows], records, inventory, methods)

        rows, = bodies(quote)
        for field, expected in [('payload', 'bool'), ('reply', 'u16')]:
            stale = deepcopy(inventory)
            stale['operations']['Debit.get'][field] = expected
            with self.assertRaisesRegex(ValueError, f'expected {expected}'):
                typed_sites.check([rows], records, stale, methods)
        stale = deepcopy(inventory)
        stale['routes'].pop()
        with self.assertRaisesRegex(ValueError, 'without a source request'):
            typed_sites.check([rows], records, stale, methods)

        edited = deepcopy(rows)
        call = next(s for s in edited['stmt'] if s[4] == 'call')
        self.assertEqual(call[-3], 'constant')
        call[-2] = call[8][1:-1].split(',')[1]  # change the u16 payload into u8
        with self.assertRaisesRegex(ValueError, 'wrong payload type'):
            typed_sites.check([edited], records, inventory, methods)

        writes = [s for s in rows['stmt'] if s[4] == 'write']
        writes[0][-1] = writes[1][-1]
        with self.assertRaisesRegex(ValueError, 'wrong future transferred'):
            typed_sites.check([rows], records, inventory, methods)


if __name__ == '__main__':
    unittest.main()
