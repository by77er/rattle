#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""From rattle/ run python3 -B tests/native_effects/correspondence/cross_crate.py."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path.cwd()
sys.path.insert(0, str(ROOT/'compiler/cli/scoped'))
import check
import await_spans
import frame_binding
import source_inventory
from combined import Program
from lower import Diagnostic


CASES = ROOT/'tests/native_effects/resumable'
PRODUCER = CASES/'input.rt'
CLIENT = CASES/'handled.rt'


class CrossCrate(unittest.TestCase):
    def test_provider_frame_and_installed_handler(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp)/'out'
            check.check(output, [f'input={PRODUCER}', f'app={CLIENT}'], None,
                        core=True, suspend=True, native=True)
            self.audit(output)

    def audit(self, output):
        subprocess.run([output/'checked/app'], check=True, timeout=15)
        self.assertIn('request proof checked without additional axioms',
                      (output/'checked/audit.log').read_text())
        proof = (output/'checked/Lib.antt').read_text()
        producer = Program(PRODUCER.read_text(), 'input')
        app = Program(CLIENT.read_text(), 'app', [producer.summary()])
        snapshot = json.loads((output/'suspensions.json').read_text())
        source_inventory.validate([producer, app], snapshot)

        # These are different frames despite both using label 1 and point 6.
        # The child read() forwarder has no poll of its own.
        polls = set()
        for p, caller, target in [(producer, 'parse', 'read'), (app, 'main', 'input::parse')]:
            crate = p.direct.crate
            report = json.loads((output/crate/'frames.json').read_text())
            data = frame_binding.frames((output/f'{crate}.frames').read_text())
            site, = report['awaits']
            self.assertEqual((site['function'], site['target'], site['label']), (caller, target, 1))
            self.assertEqual(site['crate'], crate)
            poll = site['poll']
            self.assertNotIn(poll, polls)
            polls.add(poll)
            for goal in ('sites', 'typed', 'resumes', 'binding', 'cleanup', 'cancel_storage'):
                self.assertIn(f'pub {goal}_{poll} :', proof)
            if crate == 'input':
                self.assertEqual(report['elided']['input::read']['child'], 'request')
                self.assertEqual(report['frames']['input::parse']['poll'], poll)
                self.assertIn(f"poll_port (executable_program.functions {site['constructor']}) "
                              f"(executable_program.functions {poll})", proof)
                # A one-byte shift keeps the typed label, variables and frame layout.
                row, = data[site['constructor']]['await']
                row[2] = str(int(row[2]) + 1)
                with self.assertRaisesRegex(Diagnostic, 'no typed await'):
                    await_spans.bind(p, data)
            else:
                self.assertIn(f'channel_call wiring_{poll} ', proof)
                self.assertIn(('poll input::parse', 1),
                              [(e['target'], e['sites']) for e in report['edges']])

        # Retarget a child source record without changing the imported signature.
        snapshot['crates']['input']['functions']['parse']['plan']['sites'][0]['target'] = 'parse'
        with self.assertRaisesRegex(Diagnostic, 'source suspension inventory mismatch'):
            source_inventory.validate([producer, app], snapshot)

        # Reuse the real serialized summary with the operation requirement removed.
        exported = json.loads((output/'input/effects.json').read_text())
        self.assertEqual(exported['suspended']['rows']['parse'], ['Input.read'])
        exported['suspended']['rows']['parse'] = []
        changed = output.parent/'changed.json'
        changed.write_text(json.dumps(exported, sort_keys=True, indent=2) + '\n')
        bad = output.parent/'bad'
        with self.assertRaisesRegex(Diagnostic, 'stale or altered scoped export for input'):
            check.check(bad, [f'app={CLIENT}'], None, core=True, suspend=True,
                        native=True, deps=[('input', PRODUCER, changed)])
        self.assertFalse(bad.exists())


if __name__ == '__main__':
    unittest.main()
