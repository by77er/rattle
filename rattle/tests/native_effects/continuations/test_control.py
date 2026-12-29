# SPDX-License-Identifier: Apache-2.0
import unittest

import control


class MatchedControls(unittest.TestCase):
    def test_instrumentation_is_separate(self):
        for stage in (4, 5):
            for kind in control.KINDS:
                with self.subTest(stage=stage, kind=kind):
                    traced = control.source(kind, stage, True)
                    timed = control.source(kind, stage, False)
                    self.assertEqual(traced.count('observe(events, '), 1 if kind == 'channel' else 3)
                    self.assertNotIn('observe(', timed)
                    self.assertIn('events.get() != expected', traced)
                    self.assertIn('remaining = 1u32', traced)
                    self.assertIn(f'remaining = {control.REPEATS}u32', timed)
                    self.assertEqual(traced.count('if !probe('), len(control.study.CASES))

    def test_checkpoint_oracle(self):
        expected = []
        for case in control.study.CASES:
            count, _, review = control.study.oracle(4, *case)
            digits = list(range(1, count+1))
            if review:
                digits[-1] += 4
            expected.append(int(''.join(map(str, digits)) or '0'))
        self.assertEqual(expected, [0, 1, 12, 12, 123, 123, 5, 16, 127])

    def test_missing_site_is_an_error(self):
        with self.assertRaisesRegex(ValueError, 'expected 1 copies'):
            control.replace('other()', 'observe()', 'pass')
