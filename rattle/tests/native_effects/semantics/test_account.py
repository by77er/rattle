# SPDX-License-Identifier: Apache-2.0
from itertools import product
import json
from pathlib import Path
import unittest

from account import analyze, unique
from machine import Cancel, Done, Handle, Machine, Operation, Request, Resume, bind, direct, key


def example():
    return json.loads(Path(__file__).with_name("retries.json").read_text(), object_pairs_hook=unique)


def run(flags):
    """Execute one of the retry plan's possible paths through the machine."""
    choose = Operation("Choose", bool, "sequential")
    submit = Operation("Submit", int)
    release = Operation("Release", type(None))
    audit = Operation("Audit", type(None))

    def attempt(stop):
        def decide(_, k):
            if stop:
                return bind(Request(release), lambda _: Cancel(k, 0))
            return bind(Request(audit), lambda _: bind(Resume(k, False), lambda _: Resume(k, True)))

        code = bind(Request(choose), lambda _: Request(submit, instance="primary"))
        return Handle(code, {key(choose): decide})

    # One concrete schedule serializes the worker after all three attempts.
    program = Request(submit, instance="worker")
    for stop in reversed(flags):
        program = bind(attempt(stop), lambda _, later=program: later)
    machine = Machine(Handle(program, {
        key(submit, "primary"): direct(lambda _: 1),
        key(submit, "worker"): direct(lambda _: 1),
        key(audit): direct(lambda _: None),
        key(release): direct(lambda _: None),
    }))
    assert machine.run() == Done(1)
    return machine.counts


class Accounting(unittest.TestCase):
    def test_all_retry_paths(self):
        spec = example()
        _, report = analyze(spec)
        for selector, cap in spec["limits"].items():
            self.assertEqual(report[selector]["checkout"], {"cost": cap, "exits": 1})
        self.assertEqual(report["Submit"]["attempt"], {"cost": 2, "exits": 2})
        runs = [run(flags) for flags in product((False, True), repeat=3)]
        for selector, cap in spec["limits"].items():
            def count(counts):
                return sum(n for (instance, op), n in counts.items()
                           if selector == op or selector == f"{op}@{instance}")
            self.assertEqual(max(map(count, runs)), cap)
            lowered = example()
            lowered["limits"][selector] -= 1
            with self.assertRaisesRegex(ValueError, "requires bound"):
                analyze(lowered)

    def test_input_and_scope(self):
        spec = example()
        spec["scope"] = "initial"
        self.assertEqual(analyze(spec)[1]["Submit"]["checkout"]["cost"], 6)
        spec["inputs"]["attempts"] = 0
        self.assertEqual(analyze(spec)[1]["Submit"]["checkout"]["cost"], 0)
        spec["scope"] = "all"
        self.assertEqual(analyze(spec)[1]["Submit"]["checkout"]["cost"], 1)
        spec["inputs"]["attempts"] = 4
        with self.assertRaisesRegex(ValueError, "requires bound"):
            analyze(spec)

    def test_cancel_bypasses_continuation(self):
        spec = example()
        spec["functions"]["attempt"][0] = {"cancel": "Choose", "cleanup": {"request": "Release"}}
        report = analyze(spec)[1]
        self.assertEqual(report["Release"]["checkout"]["cost"], 3)
        self.assertEqual(report["Submit"]["checkout"]["cost"], 1)
        self.assertEqual(report["Submit"]["attempt"], {"cost": 0, "exits": 0})

    def test_duplicate_and_missing_names(self):
        with self.assertRaisesRegex(ValueError, "duplicate key"):
            json.loads('{"limits":{"A":0,"A":1}}', object_pairs_hook=unique)
        for body in [
            {"call": "missing"}, {"call": "checkout"}, {"arbitrary": []},
            {"request": "unknown"}, {"request": "Choose", "resumes": False},
            {"request": "Choose", "unknown": True}, {"repeat": -1, "body": []},
            {"repeat": "unknown", "body": []}, {"either": [[]]},
            {"repeat": 1024, "body": {"request": "Choose", "resumes": 2}},
        ]:
            spec = example()
            spec["functions"]["attempt"] = body
            with self.subTest(body=body), self.assertRaises(ValueError):
                analyze(spec)
        for key, value in [("limits", {}), ("limits", {"Submit@unknown": 9}),
                           ("scope", "local"), ("limits", {"Audit": True})]:
            spec = example()
            spec[key] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                analyze(spec)

    def test_different_suffixes_per_reply(self):
        spec = example()
        spec["functions"] = {
            "checkout": [{"request": "Choose", "resumes": 2},
                         {"either": [[{"request": "Release"}], [{"request": "Submit@primary"}]]}]
        }
        report = analyze(spec)[1]
        self.assertEqual(report["Release"]["checkout"]["cost"], 2)
        self.assertEqual(report["Submit"]["checkout"]["cost"], 2)

    def test_correlated_cancellation_and_replay(self):
        spec = json.loads(Path(__file__).with_name('branch.json').read_text())
        proof, report = analyze(spec)
        self.assertIn('safe = fits_path', proof)
        self.assertEqual(report['Write']['serve'], {'cost':4, 'exits':2, 'closed_cost':2})
        spec['limits']['Write'] = 1
        with self.assertRaisesRegex(ValueError, 'requires bound 2'):
            analyze(spec)
        spec['functions']['serve'].append({'request':'Write'})
        with self.assertRaisesRegex(ValueError, 'requires bound 4'):
            analyze(spec)
