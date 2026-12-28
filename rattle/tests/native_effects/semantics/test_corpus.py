# SPDX-License-Identifier: Apache-2.0
from dataclasses import replace
import unittest

import corpus as c
from matrix import model, rejection, MUTATIONS


class Corpus(unittest.TestCase):
    def test_workload_matrix(self):
        rows = model()
        self.assertEqual(rows.keys(), c.CASES.keys())
        self.assertEqual(sum(row["undercounts"] for row in rows.values()), 29)

    def test_wrong_failure_is_not_evidence(self):
        mutation = replace(MUTATIONS["clock"], event=4)
        with self.assertRaises(c.TraceMismatch):
            rejection("clock", c.clock(), mutation)

    def test_survivor_is_not_evidence(self):
        mutation = replace(MUTATIONS["clock"], make=c.clock)
        with self.assertRaisesRegex(ValueError, "mutation survived"):
            rejection("clock", c.clock(), mutation)

    def test_oracle_must_be_unchanged(self):
        mutation = replace(MUTATIONS["clock"], make=lambda: replace(c.clock(), result=41))
        with self.assertRaisesRegex(ValueError, "changed the oracle"):
            rejection("clock", c.clock(), mutation)
