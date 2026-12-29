# SPDX-License-Identifier: Apache-2.0
"""Mutations to the checked-in protocol and paired observations."""
import json
import unittest

from counts import HERE, validate
from timing import check_trial


class TestSweep(unittest.TestCase):
    def setUp(self):
        evidence = json.loads((HERE / 'results/counts.json').read_text())
        self.rows = evidence['rows']
        self.artifacts = evidence['artifacts']

    def test_observations(self):
        validate(self.rows)

    def test_lost_external_wake(self):
        local = self.rows[-1]['local']
        local['trace'] = local['trace'].replace('7', '')
        with self.assertRaisesRegex(ValueError, 'wrong trace'):
            validate(self.rows)

    def test_early_resumption(self):
        channel = self.rows[0]['channel']
        channel['trace'] = '041'
        with self.assertRaisesRegex(ValueError, 'wrong trace'):
            validate(self.rows)

    def test_extra_channel_write(self):
        self.rows[0]['local']['counts']['cell_set'] = 1
        with self.assertRaisesRegex(ValueError, 'wrong counts'):
            validate(self.rows)

    def test_allocation(self):
        self.rows[0]['local']['allocator'][1] = [1, 0, 0, 1]
        with self.assertRaisesRegex(ValueError, 'unexpected allocation'):
            validate(self.rows)

    def test_swapped_executables(self):
        trial = json.loads((HERE / 'results/raw/reply-1-0.json').read_text())
        trial['executable_sha256']['candidate'] = self.artifacts['channel']
        with self.assertRaisesRegex(ValueError, 'changed executable_sha256'):
            check_trial(trial, 'reply', 1, 200, self.artifacts)


if __name__ == '__main__':
    unittest.main()
