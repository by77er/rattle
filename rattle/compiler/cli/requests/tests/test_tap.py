# SPDX-License-Identifier: Apache-2.0
"""Negative controls for the publication boundary. No native build required."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import tap
from certify import generate_tree


class Publication(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.output = self.root / "checked"
        self.app = self.root / "app.theorem"
        self.adapters = self.root / "adapters.theorem"

    def publish(self, candidate=None):
        tap.publish(self.output, self.app, self.adapters, candidate)

    def test_substitutions(self):
        text = tap.certificate().decode()
        rows = [r.split("\t") for r in (tap.HERE / "tap.ir").read_text().splitlines()]
        cases = {
            "weaker bound": generate_tree(rows, {"observe": dict(tap.RULE, maximum=3)}, verdict=True),
            "wrong scope": generate_tree(rows, {"observe": tap.RULE}, verdict=True, all_threads=True),
            "unrelated truth": "from std.Path use refl, ◌≡◌\npub unrelated : 0 ≡ 0\nunrelated = refl\n",
            "wrong root": text.replace("12930405624297993497", "377952266278905782"),
            "different slot": text.replace("slot_price 8876894317772602466 0", "slot_price 8876894317772602466 1"),
            "free dispatch": text.replace("eqb id 40320909304304512) 1", "eqb id 40320909304304512) 0"),
        }
        path = self.root / "author.antt"
        for label, altered in cases.items():
            with self.subTest(label=label), patch("tap.subprocess.run") as run:
                self.assertNotEqual(altered, text)
                path.write_text(altered)
                with self.assertRaisesRegex(ValueError, "candidate differs"):
                    self.publish(path)
                run.assert_not_called()
                self.assertFalse(self.output.exists())

    def test_stale_output(self):
        self.output.mkdir()
        (self.output / "app").write_bytes(b"old")
        with self.assertRaisesRegex(ValueError, "unused"):
            self.publish()
        self.assertEqual((self.output / "app").read_bytes(), b"old")

    def test_incomplete_verdict(self):
        for code, log, conditional, reason in [
            (1, tap.AUDIT, False, "no checked verdict"),
            (0, "", False, "did not audit"),
            (0, tap.AUDIT, True, "conditional verdict"),
        ]:
            def simulate(args, **kwargs):
                args[2].write_bytes(b"incomplete")
                if conditional:
                    args[2].with_suffix(".axioms").write_text("grant")
                return subprocess.CompletedProcess(args, code, stderr=log.encode())

            with self.subTest(reason=reason), patch("tap.subprocess.run", simulate):
                with self.assertRaisesRegex(ValueError, reason):
                    self.publish()
                self.assertFalse(self.output.exists())


if __name__ == "__main__":
    unittest.main()
