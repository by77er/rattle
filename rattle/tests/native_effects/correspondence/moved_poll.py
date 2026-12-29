#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""From rattle/ run python3 -B tests/native_effects/correspondence/moved_poll.py."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path.cwd()/'compiler/cli/scoped'))
import check
import frames
import frame_binding
from combined import Program
from lower import Diagnostic

SOURCE = Path(__file__).with_suffix('.rt')


class MovedPoll(unittest.TestCase):
    def test_paid_on_poll(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp)/'out'
            support = check.CheckedSupport()
            check.check(output, [f'app={SOURCE}'], None, core=True, suspend=True,
                        native=True, _support=support)
            self.audit(output)
            # A normal response must have published its request. A zero
            # budget is false even if the caller ignores the response.
            wrong = Path(temp)/'zero.rt'
            wrong.write_text(SOURCE.read_text().replace('count.new ≡ 1 ×', 'count.new ≡ 0 ×', 1))
            with self.assertRaises(subprocess.CalledProcessError) as failure:
                check.check(Path(temp)/'invalid', [f'app={wrong}'], None, core=True,
                            suspend=True, native=True, _support=support)
            self.assertEqual(failure.exception.cmd[1], 'theorem')
            self.assertFalse((Path(temp)/'invalid').exists())

    def audit(self, output):
        subprocess.run([output/'checked/app'], check=True, timeout=15)
        proof = (output/'checked/Lib.antt').read_text()
        report = json.loads((output/'app/frames.json').read_text())
        records = frame_binding.frames((output/'app.frames').read_text())
        running = [s for s in report['awaits'] if s['function'] == 'run']
        child, parent = sorted(running, key=lambda s: s['offset'], reverse=True)
        self.assertEqual((child['kind'], parent['kind']), ('request', 'invoke'))
        self.assertEqual(child['moved']['invoke'], [parent['emitted_start'], parent['emitted_end']])
        dropped, = [s for s in report['awaits'] if s['function'] == 'cancel']
        self.assertNotIn('invoke', dropped['moved'])
        self.assertNotIn(f"pub moved_{dropped['poll']} ", proof)

        closure, = records[child['constructor']]['closure_owner']
        method = records[child['constructor']]['creation'][0][0]
        caller = str(parent['poll'])
        calls = [(str(parent['root']), 'call', str(parent['constructor'])),
                 (caller, 'call', method), (method, 'call', str(child['constructor']))]
        names = {parent['root']:'app::run', int(method):closure[5]+'::FnOnce::call_once'}
        frames.check_delimiters(running, records, calls, names)
        stale = deepcopy(parent)
        stale['handlers'] = dropped['handlers']
        with self.assertRaisesRegex(ValueError, 'handler frame'):
            frames.check_delimiters([child, stale], records, calls, names)

        # Force the linked checker to expect the other closure's poll.
        goal, = [line for line in proof.splitlines() if line.startswith('pub moved_')]
        self.assertIn(f" {method} {child['poll']} ", goal)
        bad = proof.replace(goal, goal.replace(f" {child['poll']} ", f" {dropped['poll']} "))
        (output/'checked').rename(output/'original')
        try:
            with patch.object(check, 'standalone', return_value=bad):
                with self.assertRaisesRegex(ValueError, 'expected type'):
                    check.verdict(output, [('resumable', None), ('app', SOURCE)], ['core'], [], bind_frames=True)
        finally:
            import shutil
            shutil.rmtree(output/'checked', ignore_errors=True)
            (output/'original').rename(output/'checked')

    def test_no_external_await_or_counter_write(self):
        for mutation, error in [('task().await', 'external waits'),
                                ('*count = 0; perform E.get()', 'reserved request counter')]:
            with self.subTest(mutation=mutation), self.assertRaisesRegex(Diagnostic, error):
                Program(SOURCE.read_text().replace('perform E.get()', mutation, 1))


if __name__ == '__main__':
    unittest.main()
