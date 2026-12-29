# SPDX-License-Identifier: Apache-2.0
import unittest

from lower import Program


CLOCK = 'effect Clock { fn now() -> u8; }'
READ = 'fn read() -> u8 { perform Clock.now() }'


class AllowanceTests(unittest.TestCase):
    def test_checkout_translation(self):
        from pathlib import Path
        import receivers
        from lower import Diagnostic
        path = Path(__file__).resolve().parents[3]/'tests/native_effects/checkout/src/main.rt'
        program = Program(path.read_text(), 'checkout')
        inferred = program.emit(infer_allowances=True)
        plain = program.emit()
        # Never accept a default in place of an inferred limit or vice versa.
        for code, enabled in [(plain, True), (inferred, False)]:
            with self.assertRaisesRegex(Diagnostic, 'declaration mismatch'):
                receivers.validate(program, code, infer_allowances=enabled)
        for old, new in [
            ('approved-allows', 'authorize-allows'),
            ('λ v1.', 'λ v2.'),
            (' ∪ ', ' ∩ '),
            ('effects { λ', 'effects {} effects { λ'),
        ]:
            with self.subTest(old=old):
                self.assertIn(old, inferred)
                with self.assertRaisesRegex(Diagnostic, 'declaration mismatch'):
                    receivers.validate(program, inferred.replace(old, new, 1), infer_allowances=True)

    def test_callback_limit_translation(self):
        import receivers
        from lower import Diagnostic
        program = Program('effect Audit { fn record(n: u8); }'
                          'fn both<F: Fn(u8)>(f: &F, n: u8) requires { n > 0 }'
                          ' { perform Audit.record(n); f(n); }')
        code = program.emit(infer_allowances=True)
        for old, new in [('this-call f n', 'this-call f 0'),
                         ('this-call rattle_scope_arg0 n', 'this-call rattle_scope_arg0 0'),
                         ('requires { n > 0 }', '')]:
            with self.subTest(old=old):
                self.assertIn(old, code)
                with self.assertRaisesRegex(Diagnostic, 'declaration mismatch'):
                    receivers.validate(program, code.replace(old, new), infer_allowances=True)

    def test_direct_and_indirect(self):
        program = Program(CLOCK + READ + 'fn helper(t: u8) -> bool { read() == t }')
        self.assertNotIn('effects {', program.emit())
        lowered = program.emit(infer_allowances=True)
        self.assertEqual(lowered.count('RattleScope0-Clock.now-allows this-call rattle_scope_arg0'), 2)
        self.assertIn('effects { λ this-call rattle_scope_arg0. RattleScope0', lowered)
        self.assertIn('effects { λ this-call _ rattle_scope_arg0. RattleScope0', lowered)

    def test_method_union_and_instances(self):
        program = Program('effect Store { fn put(&mut self, value: u8); fn get(&self) -> u8; }'
                          'instance A: Store; instance B: Store;'
                          'fn copy() { let v = perform A.get(); perform B.put(v); }')
        code = program.emit(infer_allowances=True)
        self.assertEqual(code.count(' ∪ '), 3)
        for index in (0, 1):
            self.assertIn(f'RattleScope{index}-Store.get-allows this-call v0)', code)
            self.assertIn(f'RattleScope{index}-Store.put-allows this-call v0 v1)', code)

    def test_explicit_and_unsupported(self):
        for signature in ['fn read() -> u8 effects {}', 'fn read() -> u8 spec { manual }',
                          'fn read<T>() -> u8', 'fn read(x: Pair<u8,u8>) -> u8']:
            program = Program(CLOCK + signature + ' { perform Clock.now() }')
            self.assertEqual(program.emit(infer_allowances=True), program.emit())
        imported = Program(CLOCK + READ, 'provider').summary()
        caller = Program('fn call() -> u8 { provider::read() }', 'client', [imported])
        self.assertEqual(caller.emit(infer_allowances=True), caller.emit())



    def test_module_ceiling(self):
        program = Program(CLOCK + 'mod nested { fn read() -> u8 effects {} { perform crate::Clock.now() } }')
        self.assertEqual(program.emit(infer_allowances=True), program.emit())

    def test_actual_arguments_and_opaque_default(self):
        from allowances import explain
        program = Program('effect Audit { fn record(n: u8); fn reset(); }'
                          'fn both<F: Fn(u8)>(f: &F, n: u8) { perform Audit.record(n); f(n); }'
                          'fn other<F: Fn(u8)>(f: &F) { perform Audit.reset(); f(42); }'
                          'fn explicit() effects {} {} fn missing() {}')
        report = explain(program)
        self.assertIn('F-Fn.call-allows this-call f n', report['both']['clause'])
        self.assertIn('Audit.record-allows this-call rattle_scope_arg0 n', report['both']['clause'])
        self.assertNotIn('reset', report['both']['clause'])
        self.assertEqual(report['other']['kind'], 'unknown')
        self.assertEqual(report['explicit']['kind'], 'explicit')
        self.assertEqual(report['missing']['kind'], 'unknown')


if __name__ == '__main__':
    unittest.main()
