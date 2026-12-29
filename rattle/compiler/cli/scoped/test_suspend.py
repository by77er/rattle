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
    def test_charged_rows(self):
        producer = Program("""
            suspend effect Read { fn ask() -> u8 charges fee; }
            instance local: Read;
            pub fn get() -> u8 { perform local.ask() }
            fn twice() -> u8 { get(); get() }
        """, "data")
        code = producer.emit()
        self.assertIn("request_counted(fee, ()).await", code)
        self.assertEqual(code.count("get(fee, rattle_scope_arg0).await"), 2)
        client = Program("fn fetch() -> u8 { data::get() }", deps=[producer.summary()])
        self.assertIn("fetch(fee: &mut u8, rattle_scope_arg0:", client.emit())
        self.assertIn("data::get(fee, rattle_scope_arg0).await", client.emit())

    def test_charged_counter_is_exclusive(self):
        source = "suspend effect E { fn ask() -> u8 charges fee; }"
        for body in ("*fee = 0; perform E.ask()",
                     "handle { let fee = &mut x; perform E.ask() } with { E.ask() => None }",
                     "handle { perform E.ask() } with { forward E.ask() => None }"):
            with self.subTest(body=body), self.assertRaisesRegex(Diagnostic, "counter|cannot forward"):
                Program(source + "fn f() {" + body + "}").emit()

    def test_counter_collisions(self):
        source = "suspend effect E { fn ask() -> u8 charges fee; }"
        with self.assertRaisesRegex(Diagnostic, "distinct counters"):
            Program(source + "instance other: E; fn f() { perform other.ask(); perform E.ask(); }")
        summary = Program(source, "data").summary()
        del summary["charges"]
        with self.assertRaisesRegex(Diagnostic, "missing suspended counters"):
            Program("", deps=[summary])

    def test_distinct_instance_and_partial_scope(self):
        summary = Program(SOURCE, "producer").summary()
        self.assertEqual(summary["rows"]["partial"], ["left.peek", "right.read"])
        program = Program("fn f() { producer::partial(); }", deps=[summary])
        self.assertEqual(program.summary()["rows"]["f"], ["producer::left.peek", "producer::right.read"])
        self.assertIn("producer::partial(rattle_scope_arg0, rattle_scope_arg1).await", program.emit())

    def test_exit_rows_are_outside_their_own_boundary(self):
        program = Program(SOURCE + """
            fn branch() {
                handle { get() } with {
                    left.read() => Some(1),
                    return x: u8 -> Result<u8, u8> => Ok(get()),
                    cancel => Err(perform right.read()),
                }
            }
        """)
        self.assertEqual(program.summary()["rows"]["branch"], ["left.read", "right.read"])
        generated = program.emit()
        self.assertIn("let rattle_scope_answer: Result<u8, u8>", generated)
        self.assertIn("let x: u8 = rattle_scope_value", generated)
        self.assertIn("Ok(get(rattle_scope_arg0).await)", generated)
        self.assertIn("Err(rattle_scope_arg1.request(()).await)", generated)
        self.assertEqual(generated, program.emit())

    def test_generated_replies_bypass_local_names(self):
        program = Program(SOURCE + """
            fn Some(_x: u8) -> Option<u8> { None }
            fn example() {
                handle { pair() } with {
                    left.read() once k => k.resume(42),
                    left.peek() => ::core::option::Option::Some(false),
                    right.read() => Some(1),
                }
            }
        """)
        generated = program.emit()
        self.assertIn("::core::option::Option::Some(::resumable::once::answer(", generated)
        self.assertIn("::core::option::Option::Some(" * 3 + "rattle_scope_value", generated)
        self.assertIn("::core::option::Option::Some(rattle_scope_value)", generated)
        self.assertIn("_ => { ::core::option::Option::None }", generated)
        # Authored expressions keep their own names and meaning.
        self.assertIn("-> ::core::option::Option<u8> { Some(1) }", generated)

    def test_recursive_storage(self):
        cycle = """
            fn start() -> u8 { end() }
            fn end() -> u8 { get(); start() }
        """
        for source in [cycle, "fn looped() -> u8 { get(); looped() }"]:
            with self.assertRaisesRegex(Diagnostic, "needs indirection"):
                Program(SOURCE + source)
        generated = Program(SOURCE + cycle.replace("get(); start()", "get(); boxed start()")).emit()
        self.assertIn("::alloc::boxed::Box::pin(start(rattle_scope_arg0)).await", generated)
        with self.assertRaisesRegex(Diagnostic, "boxed requires a suspension"):
            Program(SOURCE + "fn plain() {} fn test() { boxed plain() }").emit()

    def test_transparent_forwarder(self):
        program = Program(SOURCE + """
            pub fn exposed() -> u8 { get() }
            fn checked() -> u8 ensures { result ≤ 255 } { get() }
            fn owns(value: &mut u8) -> u8 { get() }
            fn nested() -> u8 { get() }
            fn extra() -> u8 { get() + 1 }
        """)
        self.assertEqual([name for name, fn in program.functions.items() if fn.elided],
                         ["get", "nested"])
        self.assertIn("pub async fn exposed", program.emit())

    def test_invalid_exit(self):
        for clause, message in [
            ("return x: => x, cancel => 0", "missing or unbalanced"),
            ("return x -> Result<u8, u8 => x, cancel => 0", "missing or unbalanced"),
            ("return x => , cancel => 0", "missing return body"),
            ("return x => x, cancel => 0, cancel => 1", "duplicate cancel"),
            ("return x => x, cancel y => 0", "expected return value"),
            ("return x => x, cancel => get()", "unhandled suspension left.read"),
            ("return x => perform right.read(), cancel => 0", "unhandled suspension right.read"),
        ]:
            src = SOURCE + "fn main() { handle { get() } with { left.read() => None, " + clause + "} }"
            with self.subTest(clause=clause), self.assertRaisesRegex(Diagnostic, message):
                Program(src).emit()

    def test_mandatory_reply(self):
        for head, message in [
            ("left.read() once _", "expected a named local continuation"),
            ("forward left.read() once k", "without forwarding"),
        ]:
            src = SOURCE + "fn main() { handle { get() } with { " + head + " => None } }"
            with self.subTest(head=head), self.assertRaisesRegex(Diagnostic, message):
                Program(src).emit()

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
