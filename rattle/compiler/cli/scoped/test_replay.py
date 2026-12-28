# SPDX-License-Identifier: Apache-2.0
import json
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
import unittest

import check
from combined import Program
from lower import Diagnostic
from replay import infer


SOURCE = """use resumable::branches;
// branches! { infer let ignored: u8 = (1, 2); ignored }
pub fn pair() -> (u8, u8) {
    branches! { infer let x: u8 = (40u8, 2u8); x }
}
"""


class Replay(unittest.TestCase):
    def test_probe_order(self):
        seen = []

        def mir(source):
            seen.append(source)
            return CompletedProcess([], 0, "")

        source, sites = infer(SOURCE, mir)
        self.assertEqual(len(seen), 2)
        self.assertIn("sequential let x", seen[0])
        self.assertEqual(source, seen[1])
        self.assertEqual(source, SOURCE.replace("infer let x", "shared let x"))
        self.assertEqual(sites, [{"line": 4, "offset": SOURCE.index("infer let x"), "mode": "shared"}])

    def test_cannot_hide_errors(self):
        for statuses in ([1], [0, 1]):
            results = iter(statuses)
            with self.assertRaisesRegex(Diagnostic, "other error"):
                infer(SOURCE, lambda _: CompletedProcess([], next(results), "error: other error"))

    def test_refuse_unsupported(self):
        for text, expected in [
            (SOURCE.replace("resumable", "other"), "use resumable"),
            (SOURCE.replace("infer let x", "independent let x"), "disjoint"),
            (SOURCE.replace("branches! { infer let x", "wrap!(branches! { infer let x").replace("; x }", "; x })"),
             "macro argument"),
            (SOURCE.replace("    branches!", "    macro_rules! branches {} branches!"), "local macros"),
        ]:
            with self.subTest(text=text), self.assertRaisesRegex(Diagnostic, expected):
                infer(text, lambda _: self.fail("unexpected MIR trial"))

    def test_stale_dep_precedes_inference(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            src, export, out = root / "input.rt", root / "effects.json", root / "out"
            summary = Program(SOURCE, "sample").summary()
            export.write_text(json.dumps(summary, sort_keys=True, indent=2) + "\n")
            for changed in (SOURCE.replace("40u8", "41u8"), SOURCE.replace("infer let x", "shared let x")):
                src.write_text(changed)
                with self.assertRaisesRegex(Diagnostic, "stale or altered"):
                    check.check(out, [], None, True, suspend=True, deps=[("sample", src, export)],
                                infer_branches=True)
                self.assertFalse(out.exists())

    def test_requires_suspension_driver(self):
        with self.assertRaisesRegex(ValueError, "requires --suspend"):
            check.check(Path("."), [], None, True, infer_branches=True)


if __name__ == "__main__":
    unittest.main()
