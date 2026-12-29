# SPDX-License-Identifier: Apache-2.0
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from frame_binding import certificate, checked_frames, frames, layout

# A parameter donates its field after being moved. A conditional drop adds
# a flag after the fixed fields and before the shared slots.
SAMPLE = """coroutines 1
frame 10 10 20 30 40 source 0 1 1 20 20 40
solution 10 true 1
loan 10 2 0
alive 10 12 1 0
ty 10 0 Bool []
ty 10 1 Bool []
ty 10 2 Bool []
ty 10 3 Bool []
ty 10 4 Bool []
ty 10 5 Bool []
ty 10 6 Bool []
ty 10 7 Bool []
field 10 0 0
field 10 1 2
shared 10 0 3 0 1
flag 10 0 0
place 10 0 1 3
var 10 0 3 InLocal false false
var 10 1 3 InFrame true false
var 10 2 4 InLocal true false
var 10 3 5 InLocal true false
var 10 4 6 InLocal true false
await 10 1 12 42 52 4 2 3 7 13 18 1 2
""".replace(' ', '\t')
NAMES = {10:'app::run', 20:'app::run::future::impl-Future::poll',
         30:'app::run::future::impl-Future::finish', 40:'app::run::future::impl-Drop::drop'}


class Binding(unittest.TestCase):
    def test_flag_and_storage_reuse(self):
        rows = checked_frames(frames(SAMPLE), NAMES)[20]
        self.assertEqual(rows.transfers, {1:(4,5,6,(('resident',3,1),('spill',4,2),('spill',7,3)))})
        self.assertEqual(rows.sites[0].lifetimes, (0,))
        self.assertEqual(rows.sites[0].reply_type, 6)
        self.assertEqual(rows.completed, 2)
        self.assertIn('recovery_at 1 4 5 6', certificate(20,rows))

    def test_initial_flag_and_resident(self):
        source = SAMPLE.replace('place\t10\t0\t1', 'place\t10\t0\t0').replace(
            'var\t10\t0\t3\tInLocal', 'var\t10\t0\t3\tInFrame')
        frame = checked_frames(frames(source), NAMES)[20]
        self.assertEqual(frame.initial_homes, (('resident',2,1), ('spill',7,3)))
        proof = certificate(20, frame)
        for target in (20, 40):
            self.assertIn(f'initial_restore (executable_program.functions {target}) '
                          '(resident 2 1 ∷ spill 7 3 ∷ [])', proof)

    def test_changed_parameter_field(self):
        with self.assertRaisesRegex(ValueError, 'invalid parameter order'):
            layout(frames(SAMPLE.replace('field\t10\t0\t0', 'field\t10\t0\t1'))[10])

    def test_conflicting_live_storage(self):
        with self.assertRaisesRegex(ValueError, 'aliased live fields'):
            layout(frames(SAMPLE.rstrip()+'\t0')[10])

    def test_recovery_labels(self):
        for data in (SAMPLE + SAMPLE.splitlines()[-1], SAMPLE.replace('await\t10\t1', 'await\t10\t2')):
            with self.assertRaisesRegex(ValueError,'label'):
                layout(frames(data)[10])

    def test_incomplete_and_misidentified_bodies(self):
        for data in ('coroutines\t1', SAMPLE.replace('\t20\t30', '\t30\t20'),
                     SAMPLE.replace('\t40\tsource','\t-\tsource')):
            with self.assertRaises(ValueError):
                checked_frames(frames(data), NAMES)

    def test_linear_method_set(self):
        names = {k:v for k,v in NAMES.items() if k != 40}
        self.assertIn(20, checked_frames(frames(SAMPLE.replace('\t40\tsource','\t-\tsource')), names))
        with self.assertRaisesRegex(ValueError, 'wrong cleanup'):
            checked_frames(frames(SAMPLE), names)

    def test_operand_bound_to_correct_function(self):
        from frame_binding import route_owners
        typed = checked_frames(frames(SAMPLE), NAMES)
        route = dict(suspension=True, elided=False, crate='app', function='run',
                     target='Log.read', await_bytes=[42, 52])
        self.assertEqual(route_owners(typed, [route], NAMES), {0:'20'})
        for change in [dict(function='other'), dict(await_bytes=[42, 53])]:
            with self.assertRaisesRegex(ValueError, 'no typed await'):
                route_owners(typed, [dict(route, **change)], NAMES)

    def test_corrupted_join(self):
        for replacement in ['', 'alive 10 12 1 1', 'alive 10 13 1 0', 'alive 10 12 1 0 0']:
            bad = SAMPLE.replace('alive 10 12 1 0'.replace(' ', '\t'), replacement.replace(' ', '\t'))
            with self.assertRaisesRegex(ValueError, 'lifetime'):
                checked_frames(frames(bad.replace('\n\n','\n')), NAMES)

    def test_expansion_only_accepts_traced_coordinates(self):
        from frame_binding import route_owners
        records = frames(SAMPLE.replace('source', 'expansion'))
        with self.assertRaisesRegex(ValueError, 'missing macro origin'):
            checked_frames(records, NAMES)
        records[10]['origin'].append(['1', '12', '91', '103'])
        typed = checked_frames(records, NAMES)
        site, = typed[20].sites
        self.assertEqual(site.expansion, (42, 52))
        self.assertEqual(site.span, (91, 103))
        route = dict(suspension=True, elided=False, crate='app', function='run',
                     target='Log.read', await_bytes=[91, 103])
        self.assertEqual(route_owners(typed, [route], NAMES), {0:'20'})
        with self.assertRaisesRegex(ValueError, 'no typed await'):
            route_owners(typed, [dict(route, await_bytes=[42,52])], NAMES)
