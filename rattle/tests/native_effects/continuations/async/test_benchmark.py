# SPDX-License-Identifier: Apache-2.0
import contextlib
from copy import deepcopy
import io
import unittest

from benchmark import EVENTS, EXPECTED, FRAMES, compare, parse


class Controls(unittest.TestCase):
    def setUp(self):
        self.example = (
            ['request 41'] + [f'frame {i} 8 8' for i in range(len(FRAMES['example']))]
            + [f'event {EVENTS.index(event)}' for event in EXPECTED['example'].split()]
            + ['[[0,0,0,0],[17,0,0,17],[4,0,0,4],[1,1,1,2]]']
        )
        self.data = dict(schema=1, pins={}, runs=3, inputs={}, roots={'context': []},
                         unchanged={'context': {'stdout': ['ok']}},
                         diagnostic={case: dict(frames={}, trace=['poll'], counts={'poll': 1},
                             allocation_medians={'total': 21, 'poll': 4},
                             calls=[{'poll': {'allocate': 4, 'allocate_zeroed': 0, 'reallocate': 0}}])
                                     for case in FRAMES})

    def test_observations(self):
        frames, trace, row = parse('example', self.example)
        self.assertEqual(len(frames), 3)
        self.assertEqual(trace.count('poll'), 4)
        self.assertEqual(row, (21, 0, 0, 21, 4, 0, 0, 4))

    def test_reject_trace_and_calibration_changes(self):
        for event in ['register_join_waker', 'wake', 'pending', 'context_read']:
            lines = self.example.copy()
            lines.remove('event ' + str(EVENTS.index(event)))
            with self.assertRaises(ValueError):
                parse('example', lines)
        for wrong in ['[1,0,1,2]', '[1,1,1,3]']:
            lines = self.example.copy()
            lines[-1] = lines[-1].replace('[1,1,1,2]', wrong)
            with self.assertRaises(ValueError):
                parse('example', lines)

    def test_regressions(self):
        with contextlib.redirect_stdout(io.StringIO()):
            compare(self.data, self.data)
        for key, value in [('frames', {'respond': 192}), ('trace', ['poll', 'wake']),
                           ('allocation_medians', {'poll': 4, 'total': 22}),
                           ('calls', [{'poll': {'allocate': 5, 'allocate_zeroed': 0, 'reallocate': 0}}])]:
            candidate = deepcopy(self.data)
            candidate['diagnostic']['workload'][key] = value
            with self.assertRaises(ValueError):
                compare(self.data, candidate)
        candidate = deepcopy(self.data)
        candidate['unchanged']['context']['stdout'] = []
        with self.assertRaises(ValueError):
            compare(self.data, candidate)


if __name__ == '__main__':
    unittest.main()
