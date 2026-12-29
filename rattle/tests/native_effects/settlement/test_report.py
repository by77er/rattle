# SPDX-License-Identifier: Apache-2.0
import json
from pathlib import Path
import tempfile
import unittest

import proof_changes
import report


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(report.OPAQUE.read_text())

    def test_complete(self):
        report.validate(self.data, True)

    def test_omitted_control(self):
        del self.data['stages'][3]['async_control']
        with self.assertRaisesRegex(ValueError, 'variant coverage'):
            report.validate(self.data, True)

    def test_wrong_driver(self):
        self.data['stages'][0]['effects']['source_sha256'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'source'):
            report.validate(self.data, True)

    def test_missing_downstream_answer(self):
        names = self.data['stages'][3]['ordinary']['answers']
        names.remove(next(n for n in names if n.startswith('reconcile-')))
        with self.assertRaisesRegex(ValueError, 'caller'):
            report.validate(self.data, True)

    def test_cached_time_in_fresh_build(self):
        del self.data['stages'][4]['effects']['times'][1]['resumable: theorem and typing passed']
        with self.assertRaisesRegex(ValueError, 'milestones'):
            report.validate(self.data, True)

    def test_changed_median(self):
        self.data['stages'][0]['ordinary']['median_ns_per_case'] += 1
        with self.assertRaisesRegex(ValueError, 'median'):
            report.validate(self.data, True)

    def test_statement_change(self):
        data = json.loads(report.CONTENT.read_text())
        before = report.changes(data, self.data)
        answers = data['stages'][4]['effects']['answers']
        name = next(k for k in answers if k.startswith('reconcile-'))
        answers[name] = '0'*64
        self.assertIn('| 5 | Effects | 73 | 15 | 1 |', report.changes(data, self.data))
        self.assertIn('| 5 | Effects | 73 | 14 | 0 |', before)
        del answers[name]
        with self.assertRaisesRegex(ValueError, 'wrong answer set'):
            report.changes(data, self.data)

    def test_repeated_dependencies(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'listing'
            line = ('-- content hash of the statement of "Rattle-app-crate-answers.example": '
                    + 'a'*64 + '; 0 level parameters\n')
            path.write_text(line)
            self.assertEqual(proof_changes.parse(path, ['example'])['example'], 'a'*64)
            path.write_text(line + line)
            with self.assertRaisesRegex(ValueError, 'duplicate'):
                proof_changes.parse(path, ['example'])
            path.write_text('')
            with self.assertRaisesRegex(ValueError, 'unmatched'):
                proof_changes.parse(path, ['example'])
