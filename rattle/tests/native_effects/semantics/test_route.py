# SPDX-License-Identifier: Apache-2.0
from pathlib import Path
import unittest

from route import Audit, certificate
from source import Program

SCOPED = Path(__file__).resolve().parents[1] / "scoped"


def lowered(name):
    src = (SCOPED / f"{name}.rt").read_text()
    candidate = Program(src, "app", [])
    return src, candidate.emit(), candidate.summary()


def audit(src, generated, summary):
    checker = Audit()
    checker.check("app", src, generated, summary)
    return certificate(checker.edges)


class Route(unittest.TestCase):
    def test_checkout_allowances(self):
        src = (SCOPED.parent / "checkout/src/main.rt").read_text()
        program = Program(src, "checkout", [])
        code = program.emit(infer_allowances=True)
        verifier = Audit(existential=True)
        verifier.check("checkout", src, code, program.summary())
        self.assertTrue(certificate(verifier.edges))
        for changed in (program.emit(), code.replace("approved-allows", "authorize-allows"),
                        code.replace("λ v1.", "λ v2."), code.replace(" ∪ ", " ∩ "),
                        code.replace("effects { λ", "effects {} effects { λ")):
            self.assertNotEqual(code, changed)
            with self.assertRaises(ValueError):
                Audit(existential=True).check("checkout", src, changed, program.summary())

    def test_lexical_scopes(self):
        for name, edges in [("clock", 5), ("instances", 4)]:
            self.assertEqual(audit(*lowered(name)).count("pass ("), edges)

    def test_forward(self):
        src, generated, ledger = lowered("forward")
        proof = audit(src, generated, ledger)
        self.assertEqual(proof.count("pass ("), 12)
        self.assertEqual(proof.count("outer "), 7)
        for before, after in [
            ("pair(rattle_scope_arg1, rattle_scope_arg0)", "pair(rattle_scope_arg0, rattle_scope_arg1)"),
            ("delegate(rattle_scope_1)", "delegate(rattle_scope_2)"),
            ("early(rattle_scope_1)", "early(rattle_scope_2)"),
        ]:
            self.assertIn(before, generated)
            with self.subTest(before=before), self.assertRaises(ValueError):
                audit(src, generated.replace(before, after), ledger)
        for after in ["Left => forward Left", "Left => forward Unknown"]:
            with self.subTest(after=after), self.assertRaises(ValueError):
                audit(src.replace("Left => forward Right", after, 1), generated, ledger)

    def test_shadowing(self):
        src, generated, ledger = lowered("clock")
        for before, after in [
            ("expired(10, rattle_scope_2)", "expired(10, rattle_scope_1)"),
            ("expired(10, rattle_scope_1)", "expired(10, rattle_scope_2)"),
            ("value: 5", "value: 20"),
            ("Clock::now", "Clock::later"),
            ("Clock::now(rattle_scope_arg0)", "0"),
            ("read(rattle_scope_arg0)", "read()"),
        ]:
            with self.subTest(before=before), self.assertRaises(ValueError):
                audit(src, generated.replace(before, after, 1), ledger)

    def test_shared_and_exclusive_instances(self):
        src, generated, ledger = lowered("instances")
        for before, after in [
            ("rattle_scope_2, rattle_scope_1", "rattle_scope_1, rattle_scope_2"),
            ("Store::read(rattle_scope_arg1)", "Store::read(rattle_scope_arg0)"),
            ("&mut RattleScope0", "&RattleScope0"),
            ("&mut destination", "&destination"),
        ]:
            with self.subTest(before=before), self.assertRaises(ValueError):
                audit(src, generated.replace(before, after, 1), ledger)

    def test_ledger(self):
        for field in ["requests", "instances", "effects", "rows"]:
            src, generated, ledger = lowered("instances")
            ledger[field].clear()
            with self.subTest(field=field), self.assertRaises(ValueError):
                audit(src, generated, ledger)

    def test_cross_crate(self):
        provider = (SCOPED/"provider.rt").read_text()
        client = (SCOPED/"client.rt").read_text()
        first = Program(provider, "provider", [])
        second = Program(client, "app", [first.summary()])
        checker = Audit()
        checker.check("provider", provider, first.emit(), first.summary())
        checker.check("app", client, second.emit(), second.summary())
        self.assertEqual(certificate(checker.edges).count("pass ("), 4)
        changed = second.emit().replace("provider::relay(value,", "provider::inspect(value,")
        with self.assertRaises(ValueError):
            checker.check("other", client, changed, second.summary() | {"crate": "other"})
