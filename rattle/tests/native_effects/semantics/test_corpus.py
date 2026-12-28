# SPDX-License-Identifier: Apache-2.0
from collections import Counter
import unittest

from corpus import CASES
from machine import Rejected


class Corpus(unittest.TestCase):
    def test_expected_results_and_events(self):
        for name, build in CASES.items():
            with self.subTest(name=name):
                build().run()

    def test_observable_undercounts(self):
        for name, build in CASES.items():
            counts = Counter(e[1] for e in build().trace if e[0] == "request")
            self.assertTrue(counts, name)
            for key, count in counts.items():
                with self.subTest(name=name, key=key), self.assertRaisesRegex(Rejected, "over budget"):
                    build().run({key: count - 1})
