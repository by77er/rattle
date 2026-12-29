# SPDX-License-Identifier: Apache-2.0
from pathlib import Path
import sys
import unittest

import await_spans
from frames import check_delimiters
from combined import Program
from lower import Diagnostic

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'requests'))
from frame_binding import frames

CASES = Path(__file__).resolve().parents[3]/'tests/native_effects/resumable'

# Only the frame, creation and await rows from the native --coroutines projection for
# nested.rt. The first function is an elided forwarder with no await site.
NESTED = """coroutines	1
frame	14389736101139928459	14389736101139928459	8531378633731166868	722748588195771086	184054077950875006	source	11	26	3	48	48	184054077950875006
await	14389736101139928459	1	9	459	495	10	8	9	20	10	12	2	1	0	4	8
await	14389736101139928459	2	21	516	554	11	14	15	24	22	25	2	0	4	14
await	14389736101139928459	3	33	573	609	17	20	21	20	34	37	0	11	4	20
frame	6217449732159924507	11753102404703045402	13082959627174454980	4218639875692168894	11728407424622583310	source	0	13	1	14	14	11728407424622583310
await	6217449732159924507	1	10	1287	1357	1	7	8	18	11	13	7
frame	17842349951063952973	11753102404703045402	5880347901502308398	16868830058455266232	15106359601760677844	source	0	19	1	50	50	15106359601760677844
await	17842349951063952973	1	34	1523	1550	1	20	21	37	35	43	2	4	20
creation	17842349951063952973	11753102404703045402	22	1037	1558
creation	6217449732159924507	17842349951063952973	24	1279	1359
"""
SIBLINGS = """suspend effect Input { fn read() -> u8; }
fn pair() -> (Option<u8>, Option<u8>) {
    let first = handle { perform Input.read() } with { Input.read() => Some(1) };
    let second = handle { perform Input.read() } with { Input.read() => Some(2) };
    (first, second)
}
"""
PAIR = """coroutines	1
frame	10617725407666775927	6676854455493743070	2208502592495872952	3346522212544814314	3576496704834563010	source	0	14	1	10	10	3576496704834563010
await	10617725407666775927	1	6	289	328	1	4	5	15	7	9	4
frame	5405532986471690057	6676854455493743070	7133405590959741058	10382735514679306596	8130778291815857784	source	0	14	1	10	10	8130778291815857784
await	5405532986471690057	1	6	753	792	1	4	5	15	7	9	4
creation	10617725407666775927	6676854455493743070	16	281	330
creation	5405532986471690057	6676854455493743070	41	745	794
"""
COMBINE = 14389736101139928459
NAMES = {COMBINE: 'app::combine', 11753102404703045402: 'app::test'}


class AwaitSpans(unittest.TestCase):
    def setUp(self):
        self.p = Program((CASES/'nested.rt').read_text())
        self.rows = frames(NESTED)

    def test_typed_nested(self):
        self.rows[COMBINE]['await'].reverse()
        sites = await_spans.bind(self.p, self.rows, NAMES)
        self.assertEqual([(s['kind'], s['target'], s['label']) for s in sites], [
            ('call', 'next', 1), ('request', 'Gate.enter', 2), ('call', 'next', 3),
            ('call', 'combine', 1), ('scope', None, 1)])
        self.assertEqual([s['constructor'] for s in sites[-2:]],
                         [6217449732159924507, 17842349951063952973])
        self.assertEqual(sites[0]['byte_start'], 340)
        self.assertEqual(sites[0]['offset'], 336)

    def test_nested_constructor_ancestry(self):
        # app::test constructs the outer block. Its poll constructs the
        # inner block, whose own poll is where combine() must run.
        root = '11753102404703045402'
        outer, inner = '17842349951063952973', '6217449732159924507'
        poll = '5880347901502308398'
        calls = [(root, 'call', outer), (poll, 'call', inner)]
        sites = await_spans.bind(self.p, self.rows, NAMES)
        blocks = check_delimiters(sites, self.rows, calls, NAMES)
        self.assertEqual([(d['constructor'], d['caller']) for d in blocks],
                         [(int(outer), int(root)), (int(inner), int(poll))])

        for edges in [calls[:1], calls + [calls[0]], [calls[0], (root, 'call', inner)]]:
            with self.subTest(edges=edges), self.assertRaisesRegex(ValueError, 'handler frame|ancestry'):
                check_delimiters(sites, self.rows, edges, NAMES)

        # Both sites still match a legal span within the same root. The
        # typed frames retain all their original labels and transfer data.
        a, = self.rows[int(outer)]['await']
        b, = self.rows[int(inner)]['await']
        a[2:4], b[2:4] = b[2:4], a[2:4]
        swapped = await_spans.bind(self.p, self.rows, NAMES)
        with self.assertRaisesRegex(ValueError, 'handler frame|ancestry'):
            check_delimiters(swapped, self.rows, calls, NAMES)

    def test_same_depth_siblings(self):
        # Both use exactly the same operation, type, parent, label and
        # point. Only the constructor-call origins distinguish the blocks.
        p = Program(SIBLINGS)
        rows = frames(PAIR)
        root = 6676854455493743070
        names = {root: 'app::pair'}
        calls = [(str(root), 'call', str(c)) for c in rows]
        sites = await_spans.bind(p, rows, names)
        blocks = check_delimiters(sites, rows, calls, names)
        self.assertEqual([d['creation']['point'] for d in blocks], [16, 41])
        a, b = [r['await'][0] for r in rows.values()]
        a[2:4], b[2:4] = b[2:4], a[2:4]
        swapped = await_spans.bind(p, rows, names)
        with self.assertRaisesRegex(ValueError, 'wrong handler frame creation'):
            check_delimiters(swapped, rows, calls, names)

    def test_creation_provenance(self):
        sites = await_spans.bind(self.p, self.rows, NAMES)
        calls = [('11753102404703045402', 'call', '17842349951063952973'),
                 ('5880347901502308398', 'call', '6217449732159924507')]
        trace = self.rows[6217449732159924507]['creation']
        trace[0][0] = '11753102404703045402'
        with self.assertRaisesRegex(ValueError, 'wrong handler frame creation'):
            check_delimiters(sites, self.rows, calls, NAMES)
        trace.clear()
        with self.assertRaisesRegex(ValueError, 'missing or duplicate handler creation'):
            check_delimiters(sites, self.rows, calls, NAMES)

    def test_ordinary_closure_boundary(self):
        sites = await_spans.bind(self.p, self.rows, NAMES)
        calls = [('42', 'call', '17842349951063952973'),
                 ('5880347901502308398', 'call', '6217449732159924507')]
        self.rows[17842349951063952973]['creation'][0][0] = '42'
        names = {**NAMES, 42: 'app::test::closure-5::Fn::call'}
        blocks = check_delimiters(sites, self.rows, calls, names)
        self.assertEqual([d['closure_boundary'] for d in blocks], [True, False])
        names[42] = 'app::other::closure-5::Fn::call'
        with self.assertRaisesRegex(ValueError, 'ancestry'):
            check_delimiters(sites, self.rows, calls, names)

    def test_active_handlers_and_exits(self):
        program = Program((CASES/'answers.rt').read_text())
        sites = list(await_spans.generated(program))
        def keys(site):
            return [op['key'] for h in site['handlers'] for op in h['operations']]
        work, = [s for s in sites if s['target'] == 'work']
        self.assertEqual(keys(work), ['Gate.check','Writer.append','State.add'])
        exits = [s for s in sites if s['function'] == 'evaluate' and s['target'] == 'Writer.append']
        self.assertEqual(len(exits), 2)
        for exit_site in exits:
            self.assertEqual(keys(exit_site), ['Writer.append','State.add'])

    def test_forwarding_and_incoming_ports(self):
        program = Program((CASES/'forward.rt').read_text())
        call, = [s for s in await_spans.generated(program) if s['target'] == 'add']
        self.assertEqual(call['parameters'], ['Lookup.get'])
        self.assertTrue(call['handlers'][0]['operations'][0]['forward'])

    def test_wrong_owner(self):
        with self.assertRaisesRegex(Diagnostic, 'wrong typed await owner'):
            await_spans.bind(self.p, self.rows, {COMBINE: 'app::test'})

    def test_untraceable(self):
        for old, new, diagnostic in [
            ('source', 'expansion', 'untraceable expansion'),
            ('\t459\t', '\t460\t', 'no typed await'),
            ('573\t609', '459\t495', 'ambiguous typed await'),
            ('3\t33', '2\t33', 'invalid typed await label'),
        ]:
            with self.subTest(case=diagnostic), self.assertRaisesRegex(Diagnostic, diagnostic):
                await_spans.bind(self.p, frames(NESTED.replace(old, new, 1)))
        self.rows[COMBINE]['await'].append(['4', '45', '1', '2'])
        with self.assertRaisesRegex(Diagnostic, 'untraceable typed await'):
            await_spans.bind(self.p, self.rows)

    def test_unchanged_tokens_moved_bytes(self):
        self.p.code = '// 移動\n' + self.p.code
        with self.assertRaisesRegex(Diagnostic, 'no typed await'):
            await_spans.bind(self.p, self.rows)

    def test_exit_arms(self):
        p = Program((CASES/'answers.rt').read_text())
        source = p.suspended.source.encode()
        arms = {source[s['byte_start']:s['byte_end']]: (s['emitted_start'], s['emitted_end'])
                for s in await_spans.generated(p) if s['target'] == 'Writer.append'}
        self.assertEqual(arms[b'perform Writer.append(0)'], (1877, 1915))
        self.assertEqual(arms[b'perform Writer.append(9)'], (1941, 1979))

    def test_nested_payloads(self):
        p = Program("""
           suspend effect E { fn get(x: u8) -> u8; }
           fn read(x: u8) -> u8 { perform E.get(perform E.get(x)) }
        """)
        child, parent = await_spans.generated(p)
        self.assertLess(parent['emitted_start'], child['emitted_start'])
        self.assertLess(child['emitted_end'], parent['emitted_end'])
