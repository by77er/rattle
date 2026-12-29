# SPDX-License-Identifier: Apache-2.0
import json
from pathlib import Path
import tempfile
import unittest

from local_transfer import Program, tag
from combined import LocalProgram, Program as Combined
from lower import Diagnostic, checked_imports
from suspend import Program as Reference

ROOT = Path(__file__).resolve().parents[3] / 'tests/native_effects'
SIMPLE = 'suspend effect E { fn ask(n: u8) -> u8; } '


class StackTransferTests(unittest.TestCase):
    def test_operation_callbacks_do_not_suspend(self):
        for backend in (Reference, Program):
            for head in ('E.ask(n)', 'E.ask(n) once k', 'forward E.ask(n)'):
                source = SIMPLE + """
                  instance other: E;
                  fn f() {
                    handle {
                      perform other.ask(0);
                      handle { perform E.ask(1) } with {
                        HEAD => { let x = Some(perform other.ask(n)); x },
                      }
                    } with { other.ask(n) => Some(n) }
                  }
                """.replace('HEAD', head)
                with self.subTest(backend=backend, head=head), self.assertRaisesRegex(
                        Diagnostic, r'cannot suspend for other\.ask inside an operation clause'):
                    backend(source).emit()

    def test_callback_direct_call_and_macro_tokens(self):
        source = SIMPLE + """
          effect Audit { fn inspect(&self, n: u8) -> u8; }
          fn dispatch() -> Option<u8> {
            handle { perform E.ask(1) } with {
              E.ask(n) => {
                let _text = stringify!(perform E.ask(n));
                Some(perform Audit.inspect(n))
              }
            }
          }
        """
        for backend in (Combined, LocalProgram):
            with self.subTest(backend=backend):
                code = backend(source).emit()
                self.assertIn('stringify!(perform E.ask(n))', code)
                self.assertIn('Audit::inspect(rattle_direct_arg0, n)', code)

    def test_suspension_after_operation_callback(self):
        # Both exits execute outside the inner boundary. An ordinary
        # helper in the callback and an apparent request in trivia are OK.
        source = SIMPLE + """
          fn doubled(n: u8) -> u8 { n.saturating_add(n) }
          fn f() -> Option<u8> {
            handle {
              handle { perform E.ask(1) } with {
                E.ask(n) => /* perform E.ask(n) */ Some(doubled(n)),
                return n => perform E.ask(n),
                cancel => perform E.ask(0),
              }
            } with { E.ask(n) => Some(n) }
          }
        """
        for backend in (Reference, Program):
            with self.subTest(backend=backend):
                code = backend(source).emit()
                self.assertIn('Some(doubled(n))', code)
                self.assertNotIn('cancel =>', code)
                self.assertNotIn('perform E.ask(0)', code)

    def test_examples(self):
        for path in ('resumable/nested', 'resumable/instances', 'resumable/forward',
                     'continuations/mandatory/review'):
            with self.subTest(path=path):
                source = (ROOT / (path + '.rt')).read_text()
                program = Program(source)
                code = program.emit()
                self.assertEqual(program.emit(), code)
                self.assertIn('::core::ops::FnMut', code)
                for item in ('Channel', '.await', '::resumable::run', '::resumable::Port'):
                    self.assertNotIn(item, code)
                self.assertIn('Channel', Reference(source).emit())

    def test_nominal_instance_arguments(self):
        self.assertNotEqual(tag('a_b.c'), tag('a.b_c'))
        self.assertNotEqual(tag('a.b'), tag('library::a.b'))
        code = Program((ROOT / 'resumable/instances.rt').read_text()).emit()
        for key in ('debit.amount', 'credit.amount'):
            self.assertIn(f'FnMut({tag(key)}, ())', code)
            self.assertIn(f'|_: {tag(key)}, rattle_scope_arg: ()|', code)
            self.assertIn(f'({tag(key)}, rattle_scope_payload)', code)

    def test_generic_helper_with_normal_early_exit(self):
        source = SIMPLE + 'fn f<T: Drop>(x: T) { if perform E.ask(1) == 1 { return; } }'
        code = LocalProgram(source).emit()
        self.assertIn('fn f<T: Drop, RattleScopeCancel', code)
        self.assertIn('return ::core::result::Result::Ok(());', code)
        with self.assertRaisesRegex(Diagnostic, 'early exits'):
            Program(source.replace('return;', 'let g = || { return; };')).emit()

    def test_postconditions(self):
        code = Program((ROOT / 'continuations/mandatory/review.rt').read_text()).emit()
        self.assertEqual(code.count('*calls += 1;'), 2)
        self.assertEqual(code.count('|recorded: &mut u8, calls: &mut u8|'), 2)
        self.assertEqual(code.count('Err _ ↦ ( recorded.new ≡ 0 × calls.new ≤ 2 )'), 3)
        self.assertIn('::core::convert::Infallible', code)
        self.assertIn('::resumable::once::answer', code)

    def test_payload_evaluated_before_publication(self):
        code = Program(SIMPLE.replace('u8;', 'u8 charges calls;') +
                       'fn next() -> u8 { perform E.ask(perform E.ask(1),) }').emit()
        self.assertEqual(code.count('*calls += 1;'), 2)
        self.assertIn('(1); *calls += 1; rattle_scope_arg0(RattleScopeOp1_E_ask, rattle_scope_payload) })?); '
                      '*calls += 1; rattle_scope_arg0(RattleScopeOp1_E_ask, rattle_scope_payload)', code)

    def test_separate_abi_and_stale_rows(self):
        path = ROOT / 'resumable/input.rt'
        dep = Program(path.read_text(), 'input')
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / 'row.json'
            file.write_text(json.dumps(dep.summary(), indent=2, sort_keys=True) + '\n')
            inputs = [('input', path, file)]
            deps = checked_imports(inputs, Program)
            code = Program((ROOT / 'resumable/handled.rt').read_text(), deps=deps).emit()
            self.assertIn('input::parse(rattle_scope_site1_ref)?', code)
            with self.assertRaisesRegex(Diagnostic, 'stale'):
                checked_imports(inputs, Reference)
            file.write_text(file.read_text().replace('Input.read', 'Wrong.read'))
            with self.assertRaisesRegex(Diagnostic, 'stale'):
                checked_imports(inputs, Program)

    def test_open_exit_is_not_a_generated_cancellation(self):
        for body in ('return perform E.ask(1)', 'let n = f()?; perform E.ask(n)'):
            with self.assertRaisesRegex(Diagnostic, 'early exits'):
                Program(SIMPLE + 'fn read() -> u8 { ' + body + ' }').emit()


if __name__ == '__main__':
    unittest.main()
