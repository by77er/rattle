# SPDX-License-Identifier: Apache-2.0
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import samples


def pairs(*percentages):
    return [[dict(reference_ns=100_000_000, candidate_ns=percent * 1_000_000)
             for _ in range(10)] for percent in percentages]


class TimingTests(unittest.TestCase):
    def test_exact_interval(self):
        # For n=30 the inclusive ranks 10 and 21 cover 95.72% under
        # the sign test. Removing another rank per tail covers only 90.13%.
        self.assertEqual(samples.interval(range(30, 0, -1)), (10, 21))
        self.assertEqual(samples.interval(range(6)), (0, 5))
        with self.assertRaises(ValueError):
            samples.interval([])

    def test_pair_ratios_before_pooling(self):
        runs = pairs(80, 60, 120)
        for row in runs[1]:
            row.update(reference_ns=500_000_000, candidate_ns=300_000_000)
        report = samples.summarize(runs, 'dispatch', 2)
        self.assertEqual(report['median_ratio'], 0.80)
        self.assertEqual(report['run_medians'], [0.8, 0.6, 1.2])
        self.assertEqual(report['ci95'], [0.6, 1.2])
        self.assertEqual(report['decision'], 'inconclusive')
        self.assertEqual(report['median_ns_per_case'], {'reference': 50_000_000, 'candidate': 60_000_000})

    def test_thresholds(self):
        for gate, boundary in samples.LIMITS.items():
            percent = round(100 * boundary)
            self.assertEqual(samples.summarize(pairs(80, 80, percent), gate, 1)['decision'], 'pass')
            self.assertEqual(samples.summarize(pairs(80, 80, percent+1), gate, 1)['decision'], 'inconclusive')
            self.assertEqual(samples.summarize(pairs(110, 120, 130), gate, 1)['decision'], 'fail')

    def test_short_samples_are_counted(self):
        runs = pairs(80, 80, 80)
        runs[0][1]['candidate_ns'] = 1
        report = samples.summarize(runs, 'dispatch', 1)
        self.assertEqual(report['pairs'], 30)
        self.assertEqual(report['short_samples'], 1)
        self.assertEqual(report['decision'], 'inconclusive')

    def test_small_experiment_rejected(self):
        for runs in (pairs(80, 90), [pairs(80)[0]*3]):
            with self.assertRaises(ValueError):
                samples.summarize(runs, 'regression', 1)

    def test_warmups_order_and_pinning(self):
        original = os.sched_getaffinity(0)
        cpu = min(original)
        commands = []

        def invoke(command, **kwargs):
            self.assertEqual(os.sched_getaffinity(0), {cpu})
            commands.append(command[0].name)
            return subprocess.CompletedProcess(command, 0, b'ok', b'')

        with patch('samples.subprocess.run', side_effect=invoke):
            result = samples.measure(Path('/bin/true'), Path('/bin/false'),
                                     workload='test', gate='dispatch', cpu=cpu)
        self.assertEqual(commands[:6], ['false', 'true', 'true', 'false', 'false', 'true'])
        self.assertEqual(len(commands), 66)
        self.assertEqual([run[0]['first'] for run in result['runs']], ['reference', 'candidate', 'reference'])
        self.assertEqual(os.sched_getaffinity(0), original)

    def test_failed_children_restore_cpu(self):
        original = os.sched_getaffinity(0)
        for path, error in [('/bin/false', subprocess.CalledProcessError), ('/bin/echo', ValueError)]:
            with self.assertRaises(error):
                samples.measure(Path('/bin/true'), Path(path), workload='mismatch', gate='dispatch')
            self.assertEqual(os.sched_getaffinity(0), original)

    def test_replay_cli_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'run.json'
            command = [sys.executable, '-B', samples.__file__, '/bin/echo', '/bin/echo',
                       path, '--arg', 'ok', '--workload', 'smoke', '--gate', 'regression']
            summary = json.loads(subprocess.check_output(command))
            report = json.loads(path.read_text())
            self.assertEqual(report['summary'], summary)
            self.assertEqual(samples.summarize(report['runs'], report['gate'],
                                              report['cases_per_process']), summary)
            self.assertEqual(summary['decision'], 'inconclusive')
            self.assertNotEqual(subprocess.run(command, capture_output=True).returncode, 0)
            self.assertEqual(json.loads(path.read_text()), report)


if __name__ == '__main__':
    unittest.main()
