# SPDX-License-Identifier: Apache-2.0

import unittest

from suspend import Diagnostic, Program


SOURCE = """
suspend effect Input { fn read() -> u8; fn peek() -> bool; }
instance left: Input;
instance right: Input;
fn get() -> u8 { perform left.read() }
fn pair() -> (u8, bool, u8) { (get(), perform left.peek(), perform right.read()) }
fn partial() -> Option<(u8, bool, u8)> {
    handle { pair() } with { left.read() => Some(1) }
}
"""


class SuspendTests(unittest.TestCase):
    def test_distinct_instance_and_partial_scope(self):
        summary = Program(SOURCE, "producer").summary()
        self.assertEqual(summary["rows"]["partial"], ["left.peek", "right.read"])
        program = Program("fn f() { producer::partial(); }", deps=[summary])
        self.assertEqual(program.summary()["rows"]["f"], ["producer::left.peek", "producer::right.read"])
        self.assertIn("producer::partial(rattle_scope_arg0, rattle_scope_arg1).await", program.emit())

    def test_errors(self):
        for snippet, message in [
            ("instance left: Input;", "duplicate instance"),
            ("instance Input: Input;", "conflicts with an effect"),
            ("instance other: Missing;", "unknown effect"),
            ("suspend effect Input { fn other(); }", "duplicate effect"),
            ("suspend effect Bad { fn bad() ensures { True }; }", "without extra clauses"),
            ("suspend effect Bad { fn bad(x:u8,y:u8); }", "one named payload"),
            ("fn main() { partial() }", "unhandled suspension left.peek, right.read"),
            ("fn main() { handle { get() } with { forward left.read() => None } }", "unhandled suspension left.read"),
            ("fn f() { handle { get() } with { left.read() => None, cancel => 0 } }",
             "both return and cancel"),
            ("fn f() { handle { get() } with { right.read() => None } }", "no request for right.read"),
            ("fn f() { perform left.read(1) }", "incorrect payload"),
        ]:
            with self.subTest(snippet=snippet), self.assertRaisesRegex(Diagnostic, message):
                Program(SOURCE + snippet).emit()


if __name__ == "__main__":
    unittest.main()
