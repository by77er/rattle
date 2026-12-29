# SPDX-License-Identifier: Apache-2.0
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from combined import Program
from lower import Diagnostic
import mixed
import replay


CASES = Path(__file__).resolve().parents[3] / 'tests/native_effects/scoped'


class MixedTests(unittest.TestCase):
    def test_relocated_declarations(self):
        p = Program((CASES/'mixed_ordinary.rt').read_text())
        routes = p.direct.routes
        self.assertEqual([i for i, r in enumerate(routes) if r.get('ordinary')], [0, 1, 4, 6, 7])
        for i in (4, 6, 7):
            r = routes[i]
            name = r['receiver'].encode()
            self.assertEqual(r['binding_byte'], p.emit().encode().index(name))
            self.assertEqual(r['direct_binding_byte'], p.suspended.source.encode().index(name))
        self.assertNotIn('binding_byte', routes[5])

    def test_wrong_receiver(self):
        p = Program((CASES/'mixed_ordinary.rt').read_text())
        changed = p.emit().replace('read_clock(rattle_direct_1)', 'read_clock(rattle_direct_2)')
        self.assertNotEqual(changed, p.emit())
        with self.assertRaisesRegex(Diagnostic, 'suspension changed an ordinary receiver'):
            mixed.link(p.direct, p.suspended, changed)

    def test_async_and_macro_captures(self):
        for path in (CASES/'mixed.rt', CASES.parent/'multishot/main.rt'):
            p = Program(path.read_text())
            self.assertTrue(p.direct.routes)
            self.assertFalse(any(r.get('ordinary') for r in p.direct.routes))

    def test_inferred_lengths(self):
        marker = """use resumable::branches;
fn choose() -> (u8, u8) {
    branches! { infer let reply: u8 = (1u8, 2u8); reply }
}
"""
        p = Program(marker + (CASES/'mixed_ordinary.rt').read_text())
        summary = p.summary()
        offsets = [r['offset'] for r in p.direct.routes]
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root/'src/main.rt'
            source.parent.mkdir()
            with patch('replay.subprocess.run', return_value=CompletedProcess([], 0, '')):
                replay.elaborate(root, 'compiler', [], source, p, [])
            self.assertIn('shared let reply', source.read_text())
            self.assertEqual(source.read_text(), p.emit())
            self.assertEqual(summary, p.summary())
            self.assertEqual(offsets, [r['offset'] for r in p.direct.routes])
            self.assertEqual(p.direct.routes[6]['binding_byte'], source.read_bytes().index(b'rattle_direct_2'))
