# SPDX-License-Identifier: Apache-2.0
from pathlib import Path
import unittest

from combined import Program
from lower import Diagnostic
import ports

CASES = Path(__file__).resolve().parents[3]/'tests/native_effects/resumable'


class Ports(unittest.TestCase):
    def test_same_type_shadowing(self):
        program = Program((CASES/'instances.rt').read_text())
        uses = ports.validate(program.suspended, program.code)
        self.assertEqual(len(uses), 7)
        for old, new in [
            ('rattle_scope_arg1.request', 'rattle_scope_arg0.request'),
            ('rattle_scope_4_borrow, rattle_scope_2_borrow', 'rattle_scope_3_borrow, rattle_scope_2_borrow'),
            ('rattle_scope_3_borrow.request', 'rattle_scope_1_borrow.request'),
            ('Some(11)', 'Some(40)'),
            ('rattle_scope_4.split()', 'rattle_scope_3.split()'),
            ('rattle_scope_4_handler.handle', 'rattle_scope_3_handler.handle'),
        ]:
            with self.subTest(old=old):
                self.assertIn(old, program.code)
                with self.assertRaisesRegex(Diagnostic, 'suspension'):
                    ports.validate(program.suspended, program.code.replace(old, new, 1))

    def test_relay_uses_enclosing_port(self):
        p = Program((CASES/'forward.rt').read_text())
        routes = ports.validate(p.suspended, p.code)
        relay, = [r for r in routes if r['method'] == 'relay']
        self.assertEqual(relay['receiver'], 'rattle_scope_arg0')
        old = '.relay(rattle_scope_body, rattle_scope_arg0'
        self.assertIn(old, p.code)
        with self.assertRaisesRegex(Diagnostic, 'suspension port mismatch'):
            ports.validate(p.suspended, p.code.replace(old, '.relay(rattle_scope_body, rattle_scope_1_borrow'))
