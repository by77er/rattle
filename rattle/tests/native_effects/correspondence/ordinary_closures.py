#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""From rattle/ run python3 -B tests/native_effects/correspondence/ordinary_closures.py."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path.cwd()/'compiler/cli/scoped'))
import check
import channelproof
import frame_binding
import frames


SOURCE = """suspend effect E { fn get() -> u8; }
fn main() -> u8 {
    let value = handle {
        let mut answer = 1u8;
        let mut f = || {
            answer = 3;
            handle { perform E.get() } with { E.get() => Some(answer) }
        };
        let g = || { handle { perform E.get() } with { E.get() => Some(2) } };
        (perform E.get(), g(), f(), g())
    } with { E.get() => Some(1) };
    match value {
        Some((1, Some(2), Some(3), Some(2))) => 0,
        _ => 1,
    }
}
"""


# Calling the closure transfers its port into the future. Dropping it
# before the first poll does not publish a request.
MOVED = """suspend effect E { fn get() -> u8; }
fn main() -> u8 {
    let result = handle {
        let f = move || async move { perform E.get() };
        let _ = f();
        1u8
    } with { E.get() => Some(2) };
    match result {
        Some(1) => 0,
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
            blocks = [b for b in report['delimiters'] if b['closure_boundary']]
            self.assertEqual(len({b['caller'] for b in blocks}), 2)
            for block in blocks:
                self.assertIn(f"local_send {block['caller']} ", proof)
                self.assertIn(f"channel_root {block['caller']} ", proof)
            for site in report['awaits']:
                self.assertIn(f"channel_child {site['poll']} ", proof)
            self.assertEqual(proof.count('pub channel_pair_'), 3)
            self.assertEqual(proof.count('pub closure_local_'), 2)

    def test_moved_port(self):
        with tempfile.TemporaryDirectory() as temp:
            source, output = Path(temp)/'app.rt', Path(temp)/'out'
            source.write_text(MOVED)
            check.check(output, [f'app={source}'], None, core=True, suspend=True, native=True)
            subprocess.run([output/'checked/app'], check=True, timeout=15)
            proof = (output/'checked/Lib.antt').read_text()
            report = json.loads((output/'app/frames.json').read_text())
            rows = frame_binding.frames((output/'app.frames').read_text())
            block, = report['delimiters']
            site, = report['awaits']
            child = rows[site['constructor']]
            method = child['creation'][0][0]
            outer = str(rows[block['constructor']]['frame'][0][1])
            self.assertIn(f'channel_once {method} ', proof)
            self.assertIn(f'channel_call wiring_{outer} ', proof)
            self.assertIn(f'channel_child {site["poll"]} ', proof)
            self.assertIn(f'channel_call wiring_{method} ', proof)
            self.assertIn('pub channel_pair_0 ', proof)
            calls = [(str(site['root']), 'call', str(block['constructor'])),
                     (outer, 'call', method), (method, 'call', str(site['constructor']))]
            names = {site['root']:'app::main', int(method):child['closure_owner'][0][5]+'::FnOnce::call_once'}
            self.assertEqual(frames.check_delimiters([site], rows, calls, names), [block])
            with self.assertRaisesRegex(ValueError, 'exact moved FnOnce'):
                frames.check_delimiters([site], rows, calls + [calls[1]], names)
            site['moved']['closure'] += 1
            with self.assertRaisesRegex(ValueError, 'exact moved FnOnce'):
                frames.check_delimiters([site], rows, calls, names)

            # The first argument carries the closure environment. A
            # channel trace seeded from the unit argument cannot pair.
            wire, = [line for line in proof.splitlines() if f'= channel_once {method} ' in line]
            self.assertTrue(wire.endswith(' 1)'))
            bad = proof.replace(wire, wire[:-3] + ' 2)')
            (output/'checked').rename(output/'original')
            sources = [('resumable', None), ('app', source)]
            with patch.object(check, 'standalone', return_value=bad):
                with self.assertRaisesRegex(ValueError, 'expected type .false ≡ true'):
                    check.verdict(output, sources, ['core'], [], bind_frames=True)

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

        self.assertEqual(roots({'2':edge}), {(root, ('port',)):('2', 1)})
        with self.assertRaisesRegex(ValueError, 'no unique channel constructor'):
            roots({'1':edge, '2':edge})
        with self.assertRaisesRegex(ValueError, 'unexpected channel constructor owner'):
            roots({'4':edge})
        route['frames'].insert(1, [('F.set', None, 'outer')])
        self.assertEqual(roots({'2':edge}), {(root, ('port',)):('2', 1)})
        # Retarget the inner operation to a syntactically enclosing port.
        # There is no linked capture proof for this operand.
        route.update(suspension=True, receiver='outer')
        rows = [('fn', key, path) for key, path in names.items()]
        with self.assertRaisesRegex(ValueError, 'port captured across an ordinary closure'):
            channelproof.checks(rows, [route], {'2':edge}, {0:'5'})


if __name__ == '__main__':
    unittest.main()
