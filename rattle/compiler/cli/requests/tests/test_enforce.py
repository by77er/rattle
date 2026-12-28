# SPDX-License-Identifier: Apache-2.0
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from enforce import parse, resolve, obligations

POLICY = Path(__file__).with_name("dual.json").read_text()


class Policy(unittest.TestCase):
    def test_strict(self):
        for bad in [
            POLICY.replace('"all"', '"any"'),
            POLICY.replace('"scope"', '"scope":"initial","scope"'),
            POLICY.replace('"limits"', '"proof":"other.antt","limits"'),
            POLICY.replace('::main', '::other'),
            POLICY.replace('::mark', '::read'),
            POLICY.replace('::read', '::*'),
            *[POLICY.replace(':1', ':' + value) for value in ['-1', '1.0', 'true', 'null']],
        ]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse(bad)

    def test_ambiguous(self):
        spec = parse(POLICY)
        rows = [s.split() for s in (
            "fn 1 sample::main", "op sample::Probe::read 2 0",
            "op sample::Probe::mark 2 1", "local_impl 6 sample::Port 3 4",
            "impl 3 sample::Probe::read", "impl 4 sample::Probe::mark")]
        entry, ops = resolve(rows, spec)
        self.assertEqual(ops["sample::Probe::mark"]["endpoints"], [4])
        self.assertIn("meter1.direct 4 ≡ 1", obligations(spec, entry, ops))
        for extra in ("fn 5 sample::main", "op sample::Probe::read 3 1",
                      "op sample::Other::read 2 0", "impl 3 sample::Probe::mark"):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                resolve(rows + [extra.split()], spec)

    def test_claims_follow_policy(self):
        spec = json.loads(POLICY)
        spec["limits"]["sample::Probe::mark"] = 7
        ops = {name: dict(trait=12, slot=i, endpoints=[])
               for i, name in enumerate(spec["limits"])}
        self.assertIn("ConcurrentNative meter1 7", obligations(spec, 1, ops))
        spec["scope"] = "initial"
        guard = obligations(spec, 1, ops)
        self.assertIn("executable_entry 7", guard)
        self.assertIn("executable_entry 1", guard)
        self.assertNotIn("ConcurrentNative", guard)


if __name__ == "__main__":
    unittest.main()
