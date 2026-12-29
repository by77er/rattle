# SPDX-License-Identifier: Apache-2.0
import copy
import unittest

from library_frames import compare


class Differential(unittest.TestCase):
    def setUp(self):
        self.before = dict(format=1, compiler='old', extractor='old', interfaces={'core': 'a'},
                           pins={'runtime': 'b'}, workload='c',
                           crates={'runtime': dict(mir='d', frames='e', projection='f',
                                                   counts=[1, 2, 3])})
        self.after = copy.deepcopy(self.before)
        self.after.update(compiler='new', extractor='new')

    def test_distinct_builds(self):
        compare(self.before, self.after)

    def test_missing_crate(self):
        self.after['crates'].clear()
        with self.assertRaisesRegex(ValueError, 'crate set'):
            compare(self.before, self.after)

    def test_output_changes(self):
        for field in self.before['crates']['runtime']:
            altered = copy.deepcopy(self.after)
            altered['crates']['runtime'][field] = 'changed'
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, 'changed ' + field):
                compare(self.before, altered)

    def test_configuration_changes(self):
        for field in ('format', 'interfaces', 'pins', 'workload'):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, 'input: ' + field):
                compare(self.before, dict(self.after, **{field: None}))
