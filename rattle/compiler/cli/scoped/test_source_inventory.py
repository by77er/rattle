# SPDX-License-Identifier: Apache-2.0
from copy import deepcopy
from pathlib import Path
import unittest
from unittest.mock import patch
from tempfile import TemporaryDirectory
import json
import check

from combined import Program
from lower import Diagnostic
from source_inventory import inventory, validate


CASES = Path(__file__).resolve().parents[3]/'tests/native_effects/resumable'
CLOCK = """// 身份
suspend effect Clock { fn now() -> u8; }
suspend effect Other { fn now() -> u8; }
instance first: Clock;
fn read() -> u8 { perform first.now() }
"""


class InventoryTests(unittest.TestCase):
    def test_driver_reconstructs_inventory(self):
        path = CASES/'forward.rt'
        with TemporaryDirectory() as tmp, patch.object(check, 'prove', return_value=[]):
            out = Path(tmp)/'out'
            check.check(out, [f'app={path}'], None, True, suspend=True)
            records = json.loads((out/'suspensions.json').read_text())
            validate([Program(path.read_text())], records)
            self.assertEqual(records['crates']['app']['routes'],
                             json.loads((out/'routes.json').read_text()))

    def test_same_type_instance_origin(self):
        p = Program(CLOCK)
        _, node = p.suspended.instances['first']
        p.suspended.instances['first'] = ('Other', node)
        with self.assertRaisesRegex(Diagnostic, 'instance provenance'):
            inventory([p])

    def test_same_signature_dependency_substitution(self):
        p = Program(CLOCK, 'one')
        q = Program('instance city: one::first; fn now() -> u8 { perform city.now() }', 'two', [p.summary()])
        records = inventory([p, q])
        city = records['crates']['two']['operations']['city.now']
        self.assertEqual([x['declaration'] for x in city['provenance']], ['one::first.now', 'one::Clock.now'])
        self.assertEqual(city['provenance'][1]['byte'], CLOCK.encode().index(b'instance'))
        changed = Program(CLOCK.replace('first: Clock', 'first: Other'), 'one')
        self.assertEqual(changed.summary()['suspended']['operations'], p.summary()['suspended']['operations'])
        with self.assertRaisesRegex(Diagnostic, 'stale suspension imports'):
            inventory([changed, q])

    def test_call_order_and_byte_spans(self):
        p = Program(CLOCK, 'one')
        q = Program('fn now() -> u8 { one::read() }', 'two', [p.summary()])
        records = inventory([p, q])
        src = records['crates']['one']
        call, = src['functions']['read']['plan']['sites']
        self.assertEqual(CLOCK.encode()[call['byte_start']:call['byte_end']], b'perform first.now()')
        self.assertEqual(src['routes'][0]['offset'], call['offset'])
        wrapper, = records['crates']['two']['functions']['now']['plan']['sites']
        self.assertEqual(wrapper['keys'], ['one::first.now'])
        with self.assertRaises(Diagnostic):
            inventory([q])

    def test_mutations(self):
        p = Program((CASES/'instances.rt').read_text())
        records = inventory([p])
        validate([p], records)
        for change in [
                lambda r: r['routes'][0].update(receiver=r['routes'][1]['receiver']),
                lambda r: r['operations']['debit.amount'].update(reply='bool'),
                lambda r: r['functions']['collect']['plan']['sites'].pop(),
                lambda r: r['functions']['scoped']['plan']['scopes'][0]['inside']['scopes'][0]['exits'].pop('cancel'),
                lambda r: r['functions']['collect']['plan']['sites'][0].update(boxed=0)]:
            changed = deepcopy(records)
            change(changed['crates']['app'])
            with self.assertRaisesRegex(Diagnostic, 'inventory mismatch'):
                validate([p], changed)

    def test_replay_changes_only_modes(self):
        prefix = 'use resumable::branches; fn choose() { branches! { infer let x: u8 = (1,2); x } }'
        src = prefix + CLOCK
        p = Program(src)
        selected = Program(src.replace('infer', 'sequential'))
        p.suspended, p.code = selected.suspended, selected.code
        inventory([p])
        wrong = Program(src.replace('infer', 'shared').replace('first: Clock', 'first: Other'))
        p.suspended, p.code = wrong.suspended, wrong.code
        with self.assertRaisesRegex(Diagnostic, 'unexpected change'):
            inventory([p])

    def test_different_emission(self):
        p = Program((CASES/'forward.rt').read_text())
        p.code += ' fn unexpected() {}'
        with self.assertRaisesRegex(Diagnostic, 'output differs'):
            inventory([p])

    def test_forwarded_port(self):
        p = Program((CASES/'forward.rt').read_text())
        data = inventory([p])['crates']['app']
        relay, = [r for r in data['routes'] if r['method'] == 'relay']
        scope, = data['functions']['cached']['plan']['scopes']
        self.assertTrue(scope['arms'][0]['forward'])
        self.assertEqual(scope['offset'], relay['offset'])
        self.assertTrue(scope['awaits'])
