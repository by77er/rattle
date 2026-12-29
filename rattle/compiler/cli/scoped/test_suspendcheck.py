# SPDX-License-Identifier: Apache-2.0
from pathlib import Path
import unittest

from combined import Program
from lower import Diagnostic
import await_spans
import ports

CASES = Path(__file__).resolve().parents[3] / 'tests/native_effects'


class SuspensionTranslation(unittest.TestCase):
    def check_mutations(self, source, mutations):
        program = Program(source)
        ports.validate(program.suspended, program.code)
        for old, new in mutations:
            with self.subTest(old=old, new=new):
                self.assertIn(old, program.code)
                with self.assertRaisesRegex(Diagnostic, 'suspension translation mismatch'):
                    ports.validate(program.suspended, program.code.replace(old, new, 1))

    def test_nested_payload_borrows_in_evaluation_order(self):
        source = """
            suspend effect Fee {
                fn add(value: u8) -> u8 charges fee;
                fn sub(value: u8) -> u8;
            }
            fn total(x: u8) -> u8 {
                perform Fee.add(perform Fee.sub(perform Fee.add(x)),)
            }
        """
        program = Program(source)
        uses = ports.validate(program.suspended, program.code)
        spans = list(await_spans.generated(program))
        outer = source.index("perform")
        middle = source.index("perform", outer + 1)
        inner = source.rindex("perform")
        expected = [('Fee.add', inner), ('Fee.sub', middle), ('Fee.add', outer)]
        self.assertEqual([(u['key'], u['offset']) for u in uses], expected)
        self.assertEqual([(a['target'], a['offset']) for a in spans], expected)
        self.assertEqual([program.code[a['emitted_start']:a['emitted_end']] for a in spans], [
            'rattle_scope_arg0.request_counted(fee, x).await',
            'rattle_scope_arg1.request(rattle_scope_payload).await',
            'rattle_scope_arg0.request_counted(fee, rattle_scope_payload).await'])
        self.check_mutations(source, [
            ('request(rattle_scope_payload)', 'request(x)'),
            ('request_counted(fee, rattle_scope_payload)', 'request_counted(fee, x)'),
            ('let rattle_scope_payload: u8', 'let rattle_scope_payload: u16')])

    def test_helper_finishes_before_using_same_port(self):
        source = """
            suspend effect Fee { fn add(value: u8) -> u8; }
            fn bump(x: u8) -> u8 { perform Fee.add(x) }
            fn twice(x: u8) -> u8 { perform Fee.add(bump(x)) }
        """
        self.check_mutations(source, [
            ('let rattle_scope_payload: u8 = (bump(x, rattle_scope_arg0).await);',
             'let rattle_scope_payload: u8 = (bump(0, rattle_scope_arg0).await);')])

    def test_body_contracts_answers(self):
        self.check_mutations("""
            const LIMIT: u8 = 11;
            suspend effect Read { fn get(x: u8) -> u8; }
            pub fn read(x: u8) -> u8
                ensures { result ≡ x }
            { perform Read.get(x) }
            fn choose(x: u8) -> Result<u8, u8> {
                let y = 21;
                handle ensures { result ≡ x } canceled { true } {
                    read(x)
                } with {
                    Read.get(n) => Some(n),
                    cancel => Err(y),
                    return z: u8 -> Result<u8, u8> => Ok(z),
                }
            }
        """, [
            ('LIMIT: u8 = 11', 'LIMIT: u8 = 12'),
            ('async fn read', 'fn read'),
            ('ensures { result ≡ x }', 'ensures { true }'),
            ('request(x)', 'request(8)'),
            ('read(x,', 'read(y,'),
            ('let y = 21', 'let y = 23'),
            ('async ensures', 'async move ensures'),
            ('canceled { true }', 'canceled { false }'),
            ('run(rattle_scope_1_future)', 'run(other)'),
            ('z: u8 = rattle_scope_value', 'z: u8 = y'),
            ('rattle_scope_answer: Result<u8, u8>', 'rattle_scope_answer: Result<u8, u16>'),
            ('Err(y)', 'Ok(y)'),
            ('Ok(z)', 'Err(z)'),
            (').await', ')'),
        ])

    def test_metered_and_nested_payloads(self):
        self.check_mutations("""
            suspend effect E { fn add(x: u8) -> u8 charges fee; }
            fn add(x: u8) -> u8 { perform E.add(x) }
            fn twice(y: u8) -> u8 { perform E.add(add(y)) }
        """, [
            ('fee: &mut u8', 'fee: &u8'),
            ('request_counted(fee, x)', 'request_counted(fee, 1)'),
            ('add(y,', 'add(4,'),
            ('::resumable::Port', '::other::Port'),
            ('rattle_scope_arg0.request_counted(fee, x)', '*fee = 0; rattle_scope_arg0.request_counted(fee, x)'),
        ])

    def test_once_source_is_independent_of_prepared_handler(self):
        program = Program("""
            suspend effect E { fn get() -> u8; }
            fn run() -> Option<u8> {
                handle { perform E.get() } with { E.get() once k => k.resume(7) }
            }
        """)
        p = program.suspended
        ports.validate(p, program.code)
        # Corrupt both the precomputed arm and its output. A comparison
        # with just the plan's arm string would accept this change.
        scope = p.functions['run'].plan.scopes[0]
        arg, arm = scope.arms['E.get']
        self.assertIn('k.resume(7)', arm)
        scope.arms['E.get'] = (arg, arm.replace('k.resume(7)', 'k.resume(9)'))
        with self.assertRaisesRegex(Diagnostic, 'suspension translation mismatch'):
            ports.validate(p, p.emit())

    def test_once_callback_cannot_silently_discard_a_reply(self):
        program = Program("""
            suspend effect Vote { fn decide() -> bool; }
            fn ignore_reply(_vote: bool) -> Option<bool> { None }
            fn run() -> Option<bool> {
                handle { perform Vote.decide() } with { Vote.decide() once k => k.resume(false) }
            }
        """)
        ports.validate(program.suspended, program.code)
        for before, after, error in [
            ('ensures { elim result [ None ↦ ⊥ | Some _ ↦ ⊤ ] }', '', 'translation'),
            ('::core::option::Option::Some(::resumable::once::answer(',
             'ignore_reply(::resumable::once::answer(', 'port'),
        ]:
            with self.subTest(change=before), self.assertRaisesRegex(Diagnostic, f'suspension {error} mismatch'):
                ports.validate(program.suspended, program.code.replace(before, after, 1))

    def test_forwarder_and_box(self):
        self.check_mutations("""
            suspend effect E { fn read() -> u8; }
            fn leaf() -> u8 { perform E.read() }
            fn work(x: bool) -> u8 { if x { boxed work(false) } else { leaf() } }
        """, [
            ('Future<Output = u8>', 'Future<Output = u16>'),
            ('Box::pin', 'Box::new'),
            ('work(false,', 'work(true,'),
        ])

    def test_erased_charge_in_both_plan_and_output(self):
        p = Program("""
            suspend effect Pay { fn send() -> u8 charges fee; }
            fn pay() -> u8 { perform Pay.send() }
        """).suspended
        p.charges.clear()
        code = p.emit()
        self.assertNotIn('request_counted', code)
        with self.assertRaisesRegex(Diagnostic, 'operation charges'):
            ports.validate(p, code)

    def test_reassigned_instance_charge(self):
        p = Program("""
            instance debit: Payment;
            suspend effect Payment { fn send(amount: u8) charges fee; }
            fn pay() { perform debit.send(7); }
        """).suspended
        ports.validate(p, p.emit())
        p.charges['debit.send'] = 'other'
        with self.assertRaisesRegex(Diagnostic, 'operation charges'):
            ports.validate(p, p.emit())

    def test_changed_reply_type(self):
        p = Program("""
            suspend effect Pay { fn send(amount: u8) -> u8; }
            fn pay() { perform Pay.send(7); }
        """).suspended
        p.effects['Pay.send'] = ('u8', 'u16')
        with self.assertRaisesRegex(Diagnostic, 'operation signatures'):
            ports.validate(p, p.emit())

    def test_swapped_imported_row_with_identical_port_types(self):
        dep = Program("""
            suspend effect E { fn read() -> u8; fn write() -> u8; }
            pub fn both() { perform E.read(); perform E.write(); }
        """, 'data').summary()
        p = Program('fn caller() { data::both(); }', deps=[dep]).suspended
        ports.validate(p, p.emit())
        p.external['data::both'] = p.external['data::both'][::-1]
        with self.assertRaisesRegex(Diagnostic, 'imported function rows'):
            ports.validate(p, p.emit())

    def test_same_type_request_substitution(self):
        p = Program("""
            suspend effect Prices { fn posted() -> u8; fn estimate() -> u8; }
            fn post() -> u8 { perform Prices.posted() }
        """).suspended
        plan = p.functions['post'].plan
        node, args, _ = plan.calls[0]
        plan.calls[0] = node, args, 'Prices.estimate'
        plan.row = {'Prices.estimate'}
        with self.assertRaisesRegex(Diagnostic, 'operation or function target'):
            ports.validate(p, p.emit())

    def test_unjustified_recursive_row(self):
        p = Program("""
            suspend effect E { fn read() -> u8; fn write() -> u8; }
            fn visit(x: bool) -> u8 { if x { boxed visit(false) } else { perform E.read() } }
        """).suspended
        p.functions['visit'].plan.row.add('E.write')
        with self.assertRaisesRegex(Diagnostic, 'residual row'):
            ports.validate(p, p.emit())

    def test_missing_exit_request(self):
        p = Program("""
            suspend effect E { fn read() -> u8; }
            fn visit() -> u8 {
                handle { perform E.read() } with {
                    E.read() => Some(1),
                    return v => v,
                    cancel => perform E.read(),
                }
            }
        """).suspended
        p.functions['visit'].plan.scopes[0].exits['cancel'].plan.calls.clear()
        with self.assertRaisesRegex(Diagnostic, 'operation or function target'):
            ports.validate(p, p.emit())

    def test_native_corpus(self):
        cases = [CASES/'resumable'/f'{name}.rt' for name in (
            'answers', 'capture', 'cleanup', 'forward', 'generator', 'handled', 'hygiene',
            'input', 'instances', 'nested', 'recursive', 'search', 'transfer',
        )]
        cases.extend(CASES/path for path in (
            'answers/main.rt', 'disposal/main.rt', 'multishot/main.rt',
            'refinement/main.rt', 'scoped/mixed.rt', 'scoped/mixed_ordinary.rt',
        ))
        dep = Program((CASES/'resumable/input.rt').read_text(), 'input').summary()
        for src in sorted(cases):
            with self.subTest(path=src):
                program = Program(src.read_text(), deps=[dep] if src.name == 'handled.rt' else [])
                ports.validate(program.suspended, program.code)
