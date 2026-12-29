# SPDX-License-Identifier: Apache-2.0
"""Expansion-local offsets are not offsets in the generated crate."""
from pathlib import Path
import sys
import unittest

from await_spans import bind
from combined import Program
from lower import Diagnostic

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'requests'))
from frame_binding import frames

CASE = Path(__file__).resolve().parents[3]/'tests/native_effects/resumable/capture.rt'
# Keep the relevant rows from requests --coroutines for both branches! modes.
CAPTURE = """coroutines	1
frame	11636409121017475080	11636409121017475080	1029304443204073595	16482509745141364229	9127404620617663785	source	6	5	3	15	15	9127404620617663785
await	11636409121017475080	1	7	399	437	4	7	8	12	8	10	0	7
frame	12099077294921422050	17206952677255285355	13906151635537721493	5649004527002457351	14494416469581219911	source	0	10	1	14	14	14494416469581219911
await	12099077294921422050	1	10	787	836	1	6	7	14	11	13	6
frame	3690166496112230759	8626666341057939989	1527747416210968776	12685213254926428858	11535168261068336562	expansion	0	24	1	26	26	11535168261068336562
await	3690166496112230759	1	7	311	350	2	5	6	18	8	10	0	5
origin	3690166496112230759	1	7	1652	1691
frame	6964743160167530180	1235096810144294626	74978388170007071	8764334941508308561	18118712461057455757	expansion	0	24	1	26	26	18118712461057455757
await	6964743160167530180	1	7	313	352	2	5	6	18	8	10	0	5
origin	6964743160167530180	1	7	2602	2641
frame	3656016785780305329	1465670797501152020	1618323046615557354	11927964307727182588	15265232827837947824	source	0	13	1	16	16	15265232827837947824
await	3656016785780305329	1	10	3858	3902	2	6	7	15	11	13	0	6
frame	15476997700883150556	1465670797501152020	6878011601630665143	2886124316789306233	4040856551800378965	source	0	13	1	55	55	4040856551800378965
await	15476997700883150556	1	11	3547	3588	9	6	7	18	12	14	0	2	6
"""
TRACE = 'origin\t3690166496112230759\t1\t7\t1652\t1691'


class ExpansionTests(unittest.TestCase):
    def test_branch_inputs(self):
        sites = bind(Program(CASE.read_text()), frames(CAPTURE))
        self.assertEqual(len(sites), 6)
        self.assertEqual([(s['function'], s['target'], s['expansion_start'], s['emitted_start'])
                          for s in sites if 'expansion_start' in s],
                         [('explore', 'Pick.choose', 311, 1652), ('advance', 'Pick.choose', 313, 2602)])

    def test_unreliable_trace(self):
        p = Program(CASE.read_text())
        for changed, reason in [
            ('', 'untraceable expansion'),
            (TRACE.replace('1652', '1653'), 'no typed await'),
            (TRACE.replace('\t7\t', '\t8\t'), 'untraceable expansion'),
            (TRACE + '\n' + TRACE, 'ambiguous expansion origin'),
            (TRACE + '\n' + TRACE.replace('\t7\t', '\t8\t'), 'unused expansion origin'),
            (TRACE.replace('1652\t1691', '2602\t2641'), 'ambiguous typed await span'),
        ]:
            with self.subTest(reason=reason), self.assertRaisesRegex(Diagnostic, reason):
                bind(p, frames(CAPTURE.replace(TRACE + '\n', changed + '\n' if changed else '')))
