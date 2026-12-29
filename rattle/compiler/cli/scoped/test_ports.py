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

    def test_counter_substitution(self):
        p = Program("""
            suspend effect E { fn read() -> u8 charges fee; }
            fn get(x: &mut u8) -> u8 { perform E.read() }
            fn relay(x: &mut u8) -> u8 { get(x) }
        """)
        ports.validate(p.suspended, p.code)
        for use in ('request_counted(fee,', 'get(x, fee,'):
            self.assertIn(use, p.code)
            with self.assertRaisesRegex(Diagnostic, 'suspension counter mismatch'):
                ports.validate(p.suspended, p.code.replace(use, use.replace('fee', 'x')))

    def test_relay_uses_enclosing_port(self):
        p = Program((CASES/'forward.rt').read_text())
        routes = ports.validate(p.suspended, p.code)
        relay, = [r for r in routes if r['method'] == 'relay']
        self.assertEqual(relay['receiver'], 'rattle_scope_arg0')
        self.assertEqual(relay['slot'], 2)
        old = '.relay(rattle_scope_body, rattle_scope_arg0'
        self.assertIn(old, p.code)
        with self.assertRaisesRegex(Diagnostic, 'suspension port mismatch'):
            ports.validate(p.suspended, p.code.replace(old, '.relay(rattle_scope_body, rattle_scope_1_borrow'))

    def test_swapping_two_poll_operands_cannot_reorder_the_witness(self):
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'requests'))
        from portproof import Parameters
        program = Program((CASES/'instances.rt').read_text())
        routes = ports.validate(program.suspended, program.code)
        rows = [('fn', '1', 'app::collect'),
                ('fn', '2', 'app::collect::future::impl-Future::poll'),
                ('fn', '3', 'resumable::impl-Port-T::request')]
        rows.extend(('arg', '1', str(i), f'rattle_scope_arg{i}') for i in range(3))
        params = Parameters(rows, routes)
        events = [('call', '3', [v]) for v in ('v3', 'v2', 'v4')]
        self.assertEqual(params.checks({'2': events}).count(' : poll_port '), 3)
        events[0], events[1] = events[1], events[0]
        with self.assertRaisesRegex(ValueError, 'wrong linked port debit.amount'):
            params.checks({'2': events})

    def test_linked_counter_is_distinct_from_ordinary_mutable_argument(self):
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'requests'))
        from portproof import Parameters
        program = Program("""
            suspend effect E { fn read() -> u8 charges fee; }
            fn get(x: &mut u8) -> u8 { perform E.read() }
            fn relay(x: &mut u8) -> u8 { get(x) }
        """)
        routes = ports.validate(program.suspended, program.code)
        rows = [('fn', '5', 'resumable::impl-Port-T::request_counted')]
        for key, name in [(1, 'get'), (3, 'relay')]:
            rows += [('fn', str(key), 'app::'+name),
                     ('fn', str(key+1), 'app::'+name+'::future::impl-Future::poll')]
            rows += [('arg', str(key), str(i), label)
                     for i, label in enumerate(('x', 'fee', 'rattle_scope_arg0'))]
        params = Parameters(rows, routes)
        events = {'2': [('call', '5', ['v4', 'v3', '?'])],
                  '4': [('call', '1', ['v2', 'v3', 'v4'])]}
        self.assertEqual(params.checks(events).count('pub charge_operand_'), 2)
        for owner in events:
            events[owner][0][2][1] = 'v2'
            with self.assertRaisesRegex(ValueError, 'wrong linked port'):
                params.checks(events)
            events[owner][0][2][1] = 'v3'
