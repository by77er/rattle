#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""From rattle/ run python3 -B tests/native_effects/correspondence/ordinary_closures.py."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path.cwd()/'compiler/cli/scoped'))
import check
import channelproof


SOURCE = """suspend effect E { fn get() -> u8; }
fn main() -> u8 {
    let f = || { handle { perform E.get() } with { E.get() => Some(1) } };
    let g = || { handle { perform E.get() } with { E.get() => Some(2) } };
    match (g(), f(), g()) {
        (Some(2), Some(1), Some(2)) => 0,
        _ => 1,
    }
}
"""


class OrdinaryClosures(unittest.TestCase):
    def test_repeated_invocations(self):
        with tempfile.TemporaryDirectory() as temp:
            source, output = Path(temp)/'app.rt', Path(temp)/'out'
            source.write_text(SOURCE)
            check.check(output, [f'app={source}'], None, core=True, suspend=True, native=True)
            subprocess.run([output/'checked/app'], check=True, timeout=15)
            proof = (output/'checked/Lib.antt').read_text()
            report = json.loads((output/'app/frames.json').read_text())
            blocks = report['delimiters']
            self.assertEqual(len({b['caller'] for b in blocks}), 2)
            for block in blocks:
                self.assertTrue(block['closure_boundary'])
                self.assertIn(f"channel_root {block['caller']} ", proof)
            for site in report['awaits']:
                self.assertIn(f"channel_child {site['poll']} ", proof)
            self.assertEqual(proof.count('pub channel_pair_'), 2)

    def test_malformed_constructor_paths(self):
        root = 'app::main'
        names = {'1': root, '2': root+'::closure-3::Fn::call',
                 '3': root+'::closure-2::async-block', '4': 'app::other::closure-3::Fn::call'}
        names['5'] = names['3'] + channelproof.POLL
        functions = {path:key for key,path in names.items()}
        route = dict(crate='app', function='main', key='E.get',
                     frames=[[('E.get', None, 'port')], []])
        edge = [('call', '3', [])]

        def roots(events):
            return channelproof.closure_roots([route], functions, names, events, {0:'5'})

        self.assertEqual(roots({'2':edge}), {(root, ('port',)):'2'})
        with self.assertRaisesRegex(ValueError, 'no unique channel constructor'):
            roots({'1':edge, '2':edge})
        with self.assertRaisesRegex(ValueError, 'unexpected channel constructor owner'):
            roots({'4':edge})
        route['frames'].insert(1, [('F.set', None, 'outer')])
        with self.assertRaisesRegex(ValueError, 'across an ordinary closure'):
            roots({'2':edge})


if __name__ == '__main__':
    unittest.main()
