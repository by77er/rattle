# SPDX-License-Identifier: Apache-2.0
import json
from pathlib import Path
import unittest

from source import infer

SCOPED = Path(__file__).resolve().parents[1] / "scoped"


def client(expr):
    provider = (SCOPED / "provider.rt").read_text()
    consumer = (SCOPED / "client.rt").read_text().replace("read(42)", expr)
    return infer([("provider", provider), ("app", consumer)])


class Source(unittest.TestCase):
    def test_cross_crate(self):
        spec, sites, policy, _ = client("read(42)")
        self.assertEqual(policy, json.loads((SCOPED / "observe.json").read_text()))
        self.assertEqual(sites[0]["function"], "provider::inspect")
        self.assertEqual(set(spec["functions"]), {
            "provider::inspect", "provider::relay", "app::read", "app::main",
        })

    def test_module_policies(self):
        src = (SCOPED/'modules.rt').read_text()
        app = (SCOPED/'modules_client.rt').read_text()
        a, b = ('provider::'+name+'::Source::read' for name in ('a','b'))
        original, sites, policy, _ = infer([('provider',src),('app',app)])
        self.assertEqual(policy['limits'], {a:1, b:1})
        self.assertEqual(original['limits'][a+'@provider::a::Here'], 1)
        self.assertEqual(sites[1]['function'], 'provider::b::get')
        changed = src.replace('{ (first(), second()) }','{ let _extra = first(); (first(), second()) }')
        self.assertEqual(infer([('provider',changed),('app',app)])[2]['limits'], {a:2, b:1})

    def test_path_costs(self):
        for expr, expected in [
            ("read(read(42))", 2),
            ("if true { read(42) } else { read(read(42)) }", 2),
            ("if read(42) == 42 { read(42) } else { read(read(42)) }", 3),
        ]:
            self.assertEqual(client(expr)[2]["limits"]["provider::Tap::observe"], expected)

    def test_scopes(self):
        for fixture, limits in [
            ("clock", {"app::Clock::now": 3}),
            ("instances", {"app::Store::read": 1, "app::Store::put": 1,
                           "app::Store::read@app::Source": 1, "app::Store::put@app::Destination": 1}),
        ]:
            spec, _, policy, _ = infer([("app", (SCOPED / f"{fixture}.rt").read_text())])
            self.assertEqual(spec["limits"], limits)
            self.assertFalse(any("@" in k for k in policy["limits"]))

    def test_unknown_work(self):
        for expr in [
            "while true { read(42) }", "unknown(read(42))", "callback!(read(42))",
            "move || read(42)", "perform Unknown.now()",
        ]:
            with self.subTest(expr=expr), self.assertRaises(ValueError):
                client(expr)
        with self.assertRaises(ValueError):
            infer([("app", (SCOPED / "higher.rt").read_text())])
