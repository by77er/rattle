# SPDX-License-Identifier: Apache-2.0
"""Reject incomplete retained application evidence without running a build."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'bootstrap'))
import hosted


class HostedEvidence(unittest.TestCase):
    def test_incomplete_or_changed_summaries(self):
        revision = 'a' * 40
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for marker in ('revision', 'passed'):
                (root/marker).write_text(revision + '\n')
            for case, names in hosted.STATEMENTS.items():
                lines = ['kernel: new', 'kernel: proved', 'checked: 123 items']
                for name in names:
                    lines.append(f'-- content hash of the statement of "{name}": ' +
                                 '0' * 64 + '; 0 level parameters')
                    lines.append('-- it rests on 3 other items; items that took an answer from native code: 0; axioms: none')
                (root/f'{case}.summary').write_text('\n'.join(lines) + '\npassed\n')
            self.assertEqual(len(hosted.kernels(root, revision)), 4)
            with self.assertRaises(ValueError):
                hosted.kernels(root, 'b' * 40)
            path = root/'abstract.summary'
            original = path.read_text()
            for required in ('effects.Direct.checked', 'effects.Mixed.resume_checked',
                             'effects.Mixed.verified', 'effects.Mixed.no_spin',
                             'effects.Mixed.cancel_trace'):
                with self.subTest(statement=required), self.assertRaises(ValueError):
                    path.write_text(original.replace(required, 'missing'))
                    hosted.kernels(root, revision)
            path.write_text(original)
            path = root/'reservation.summary'
            good = path.read_text()
            for missing in ['kernel: proved', 'admission-returns', 'channel_pair_1', 'port_operand_0',
                            'charge_operand_0', 'mandatory-returns', 'axioms: none', 'passed']:
                with self.subTest(missing=missing), self.assertRaises(ValueError):
                    path.write_text(good.replace(missing, 'missing', 1))
                    hosted.kernels(root, revision)
