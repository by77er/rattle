# SPDX-License-Identifier: Apache-2.0
import json
import tempfile
import unittest
from pathlib import Path

from lower import Diagnostic, Program, checked_imports


CASES = Path(__file__).resolve().parents[3]/'tests/native_effects/scoped'
CLOCK = 'effect Clock { fn now() -> u8; }'
READ = 'fn read() -> u8 { perform Clock.now() }'


class ScopeTests(unittest.TestCase):
    def test_recursive_receiver_without_request(self):
        p = Program(CLOCK + ' fn a() -> u8 { b() } fn b() -> u8 { a() }')
        # A consistent, nonminimal fixed point would introduce unused borrows.
        for fn in p.functions.values():
            fn.row['Clock'] = False
        with self.assertRaisesRegex(Diagnostic, 'direct receiver requirements disagree'):
            p.emit()

    def test_receiver_exclusivity(self):
        for exclusive in (True, False):
            with self.subTest(exclusive=exclusive):
                clock = CLOCK.replace('now()', 'now(&mut self)') if exclusive else CLOCK
                p = Program(clock + READ + ' fn wrap() -> u8 { read() }')
                p.functions['wrap'].row['Clock'] = not exclusive
                with self.assertRaisesRegex(Diagnostic, 'direct receiver requirements disagree'):
                    p.emit()

    def test_same_type_direct_operation_substitution(self):
        p = Program("""
            effect Prices { fn posted() -> u8; fn estimate() -> u8; }
            fn post() -> u8 { perform Prices.posted() }
        """)
        p.functions['post'].sites[0].operation = 'estimate'
        with self.assertRaisesRegex(Diagnostic, 'direct request mismatch'):
            p.emit()

    def test_same_row_direct_target_substitution(self):
        dep = Program(CLOCK + READ + READ.replace('read', 'peek'), 'data')
        for expression in ('now()', 'apply(&now)', '{ let task = data::read; task() }'):
            with self.subTest(expression=expression):
                p = Program("""
                    use data::read as now;
                    fn apply<F: Fn() -> u8>(f: &F) -> u8 { f() }
                    fn caller() -> u8 { """ + expression + " }", 'app', [dep.summary()])
                p.emit()
                # The generated call still spells the source name, while
                # an incorrect route would identify data::peek as its target.
                site, = [s for s in p.functions['caller'].sites if s.target == 'data::read']
                site.target = 'data::peek'
                with self.assertRaisesRegex(Diagnostic, 'direct target mismatch'):
                    p.emit()

    def test_empty_row_direct_target_substitution(self):
        p = Program('fn one() -> u8 { 1 } fn two() -> u8 { 2 } fn f() -> u8 { one() }')
        p.functions['f'].sites[0].target = 'two'
        with self.assertRaisesRegex(Diagnostic, 'direct target mismatch'):
            p.emit()

    def test_direct_argument_group_substitution(self):
        p = Program(CLOCK + READ + ' fn f() { read(); read(); }')
        a, b = p.functions['f'].sites
        a.args, b.args = b.args, a.args
        with self.assertRaisesRegex(Diagnostic, 'direct arguments mismatch'):
            p.emit()

    def test_callback_path_extent(self):
        p = Program(CLOCK + READ + ' fn f() { let task = crate::read; task(); }')
        p.functions['f'].sites[0].callback_end -= 1
        with self.assertRaisesRegex(Diagnostic, 'callback extent mismatch'):
            p.emit()

    def test_body_relation(self):
        import receivers
        p = Program((CASES/'forward.rt').read_text())
        code = p.emit()
        # Preserve the sequence of observed receivers in every mutation.
        for old, new in [
            ('rattle_scope_arg0, 1)', 'rattle_scope_arg0, 2)'),
            ('(first, second)', '(second, first)'),
            ('if a.value == 19', 'if a.value != 19'),
            ('Counter::advance(', 'Other::advance('),
            ('let first = Counter::', 'if false { return (0, 0); } let first = Counter::'),
        ]:
            with self.subTest(old=old):
                self.assertIn(old, code)
                with self.assertRaisesRegex(Diagnostic, 'body mismatch'):
                    receivers.validate(p, code.replace(old, new, 1))
        receivers.validate(p, code.replace('let first', 'let /* ordinary comment */ first'))

    def test_handler_relation(self):
        import receivers
        p = Program("""
            mod nested {
                pub effect Counter<T> {
                    #[unconfined]
                    fn sample(x: T) -> T ensures { result ≡ x };
                    fn clear(&mut self);
                }
                struct Buffer { value: u8 }
                handler Counter<u8> for Buffer {
                    fn sample(x: u8) -> u8 effects {} { 41 }
                    fn clear(&mut self) { self.value = 0; }
                }
                impl Buffer { fn initial() -> u8 { 7 } }
            }
        """)
        code = p.emit()
        for old, new in [
            ('{ 41 }', '{ 42 }'),
            ('{ 41 }', '{ std::io::write(2, &[42]); 41 }'),
            ('self.value = 0;', ''),
            ('Counter<u8> for Buffer', 'Counter<u8> for Other'),
            ('Counter<u8> for Buffer', 'Counter<u16> for Buffer'),
            ('handler Counter', 'impl Counter'),
            ('pub effect', 'effect'),
            ('mod nested', 'mod other'),
            ('#[unconfined]', ''),
            ('ensures { result ≡ x }', 'ensures { true }'),
            ('effects {}', 'effects { panics }'),
            ('sample(&self, x: T)', 'sample(x: T)'),
            ('sample(&self, x: u8)', 'sample(&mut self, x: u8)'),
            ('clear(&mut self)', 'clear(&self)'),
            ('clear(&mut self) {', 'clear(&self) {'),
            ('fn initial() -> u8 { 7 }', 'fn initial() -> u8 { 9 }'),
            ('{ 41 }', '{ 41 } fn extra(&self) {}'),
        ]:
            with self.subTest(old=old, new=new):
                self.assertIn(old, code)
                with self.assertRaisesRegex(Diagnostic, 'declaration mismatch'):
                    receivers.validate(p, code.replace(old, new, 1))
        receivers.validate(p, code.replace('41', '/* preserved */ 41'))

    def test_handler_boundaries(self):
        import receivers
        src = CLOCK + ' struct Fixed; handler Clock for Fixed { fn now() -> u8 { 18 } } ' + READ
        p = Program(src)
        code = p.emit()
        item = 'handler Clock for Fixed { fn now(&self) -> u8 { 18 } }'
        self.assertIn(item, code)
        for changed in (code.replace(item, ''), code + item, code.replace(item, '') + item):
            with self.assertRaisesRegex(Diagnostic, 'declaration mismatch'):
                receivers.validate(p, changed)

    def test_direct_native_corpus(self):
        groups = [
            ('clock',), ('annotations',), ('instances',), ('higher',), ('shadow',),
            ('loop',), ('forward',), ('consumed',), ('log',), ('generic',), ('install',),
            ('pair', 'aliases'), ('pair', 'compare'), ('middleware', 'exclusive'),
            ('middleware', 'tails'), ('recur', 'recur_client'), ('provider', 'client'),
            ('provider', 'alternate', 'substitute'),
        ]
        for group in groups:
            with self.subTest(group=group):
                deps = []
                for name in group:
                    program = Program((CASES/f'{name}.rt').read_text(), name, deps)
                    program.emit()
                    program.emit(infer_allowances=True)
                    deps.append(program.summary())

    def test_free_signature_relation(self):
        import receivers
        p = Program("""
            effect Cell<T> { fn read() -> T; fn write(&mut self, n: T); }
            instance A: Cell<u8>;
            instance B: Cell<u16>;
            #[unconfined]
            pub fn sample<F: Fn(u8), /* keep */ >(f: &F, n: u8,) -> u8
                requires guard { n > 0 }
                ensures { result ≡ n }
                effects { panics }
                canceled { true }
            {
                f(n);
                perform B.write(7);
                perform A.read()
            }
            fn plain(n: u8) -> u8 spec { manual } { n }
        """)
        code = p.emit()
        self.assertIn('Fn(u8), /* keep */ RattleScope0', code)
        for old, new in [
            ('#[unconfined]', ''),
            ('pub fn sample', 'fn sample'),
            ('F: Fn(u8)', 'F: FnMut(u8)'),
            ('RattleScope0: Cell<u8>', 'RattleScope0: Other<u8>'),
            ('RattleScope1: Cell<u16>', 'RattleScope1: Cell<u8>'),
            ('f: &F, n: u8', 'n: u8, f: &F'),
            ('rattle_scope_arg0: &RattleScope0', 'rattle_scope_arg0: &mut RattleScope0'),
            ('rattle_scope_arg1: &mut RattleScope1', 'rattle_scope_arg1: &RattleScope1'),
            ('rattle_scope_arg0: &RattleScope0', 'rattle_scope_arg0: &RattleScope1'),
            ('rattle_scope_arg0:', 'other:'),
            ('RattleScope1) -> u8', 'RattleScope1) -> u16'),
            ('requires guard { n > 0 }', 'requires guard { n > 1 }'),
            ('requires guard', 'requires other'),
            ('ensures { result ≡ n }', ''),
            ('effects { panics }', 'effects {}'),
            ('canceled { true }', 'canceled { false }'),
            ('plain(n: u8)', 'plain(n: u16)'),
            ('spec { manual }', 'spec { other }'),
        ]:
            with self.subTest(old=old, new=new):
                self.assertIn(old, code)
                with self.assertRaisesRegex(Diagnostic, 'declaration mismatch'):
                    receivers.validate(p, code.replace(old, new, 1))
        with self.assertRaisesRegex(Diagnostic, 'changed free function declarations'):
            receivers.validate(p, code.replace('fn sample', 'fn other'))

    def test_receiver_position(self):
        import receivers
        p = Program(CLOCK + """
            struct Fixed { value: u8 }
            handler Clock for Fixed { fn now(&self) -> u8 { self.value } }
            fn probe(decoy: &Fixed) -> u8 { perform Clock.now() }
            fn run(a: &Fixed, b: &Fixed) -> u8 {
                handle { probe(a) } with { Clock => b }
            }
        """)
        code = p.emit()
        bad = code.replace('probe(a, rattle_scope_1)', 'probe(rattle_scope_1, a)')
        self.assertNotEqual(code, bad)
        with self.assertRaisesRegex(Diagnostic, 'receiver mismatch'):
            receivers.validate(p, bad)

    def test_ordinary_sibling_import(self):
        source = "use crate::shares::{self, Share}; fn get() { shares::get(); }"
        self.assertEqual(Program(source).emit(), source)
        with self.assertRaisesRegex(Diagnostic, 'qualified import'):
            Program('mod shares { pub effect Clock { fn now(); } } '
                    'use crate::shares::{Clock, get};')

    def test_modules(self):
        provider = Program((CASES/'modules.rt').read_text(), 'provider')
        summary = provider.summary()
        self.assertEqual(summary['rows']['crate::compare::both'],
                         {'crate::a::Here':False,'crate::b::Here':False})
        src = (CASES/'modules_client.rt').read_text()
        client = Program(src, 'app', [summary])
        self.assertNotIn('::Here as', client.emit())
        self.assertEqual(client.instances['provider::b::Here'], 'provider::b::Source')
        self.assertEqual(client.arguments['provider::a::Here'], ['u8'])
        self.assertFalse(client.functions['main'].row)
        with self.assertRaisesRegex(Diagnostic, 'ambiguous scoped name'):
            Program(src.replace('as Left;', 'as main;'), 'app', [summary])
        with self.assertRaisesRegex(Diagnostic, 'duplicate scoped import'):
            Program(src.replace('as Right;', 'as Left;'), 'app', [summary])
        with self.assertRaisesRegex(Diagnostic, 'module conflicts'):
            Program('mod provider {}', 'app', [summary])

    def test_specialized_instance(self):
        p = Program((CASES/'generic.rt').read_text(), 'data')
        self.assertEqual(p.summary()['arguments'], {'Octet':['u8']})
        client = Program('fn relay() -> u8 { data::read() }', 'client', [p.summary()])
        self.assertIn('RattleScope0: data::Lookup<u8>', client.emit())
        with self.assertRaisesRegex(Diagnostic, 'primitive instance type'):
            Program('instance Wrong: Lookup<Local>;')
        summary = p.summary()
        summary['arguments']['Octet'] = ['u8> {}']
        with self.assertRaisesRegex(Diagnostic, 'invalid imported effect arguments'):
            Program('', 'client', [summary])

    def test_dependency_snapshot(self):
        with tempfile.TemporaryDirectory() as root:
            src = Path(root)/'provider.rt'
            export = Path(root)/'effects.json'
            src.write_text((CASES/'provider.rt').read_text())
            summary = Program(src.read_text(),'provider').summary()
            export.write_text(json.dumps(summary,indent=2,sort_keys=True)+'\n')
            args = [('provider',src,export)]
            self.assertEqual(checked_imports(args),[summary])
            # Same operations and arities, different contract.
            original = src.read_text()
            src.write_text(original.replace('result ≡ value','result ≡ 0',1))
            with self.assertRaisesRegex(Diagnostic, 'stale or altered'):
                checked_imports(args)
            src.write_text(original)
            summary['rows']['relay']['Tap'] = 0
            export.write_text(json.dumps(summary,indent=2,sort_keys=True)+'\n')
            with self.assertRaisesRegex(Diagnostic, 'stale or altered'):
                checked_imports(args)

    def test_shadow(self):
        p = Program((CASES/'clock.rt').read_text())
        self.assertEqual(p.summary()['rows'], dict(read={'Clock':False},
                         expired={'Clock':False},main={}))
        code = p.emit()
        self.assertEqual(code.count('expired(10, rattle_scope_1)'),2)
        self.assertEqual(code.count('expired(10, rattle_scope_2)'),1)

    def test_missing(self):
        with self.assertRaisesRegex(Diagnostic, r'main -> run -> read -> Clock.now'):
            Program(CLOCK + READ + 'fn run() -> u8 { read() } fn main() -> u8 { run() }')

    def test_shadowed_outer(self):
        # The inner clock removes only Clock. Other operations must propagate.
        p = Program(CLOCK + READ + 'effect Log { fn mark(); }'
                    'fn mixed() { handle { read(); perform Log.mark(); } with { Clock => c } }')
        self.assertEqual(p.functions['mixed'].row,{'Log':False})

    def test_cycle(self):
        p = Program(CLOCK + READ + 'fn a() { b() } fn b() { a(); read(); }')
        self.assertEqual(p.functions['a'].row,{'Clock':False})
        self.assertEqual(p.functions['b'].row,{'Clock':False})

    def test_diagnostic_crosses_crates(self):
        dep = Program((CASES/'provider.rt').read_text(),'provider')
        with self.assertRaisesRegex(Diagnostic, 'provider:10:5: unhandled provider::Tap via '
                                    'main -> provider::relay -> inspect -> Tap.observe'):
            Program('fn main(){provider::relay(0);}', 'app', [dep.summary()])
        with self.assertRaisesRegex(Diagnostic, 'unknown effect Missing'):
            Program('fn main(){ perform Missing.read() }')

    def test_two_open_callbacks(self):
        dep = Program((CASES/'pair.rt').read_text(),'pair')
        src = (CASES/'compare.rt').read_text()
        app = Program(src, 'app', [dep.summary()])
        self.assertEqual(dep.summary()['callbacks']['equal'], {'0':'Fn','1':'Fn'})
        self.assertEqual(app.functions['agrees'].row, {'Primary':False, 'Replica':False})
        self.assertFalse(app.functions['main'].row)
        with self.assertRaisesRegex(Diagnostic, 'unhandled Replica'):
            Program(src.replace('Replica => &b,', ''), 'app', [dep.summary()])

    def test_forward_arm_in_combined_driver(self):
        from combined import Program as Combined
        src = (CASES.parent/'resumable/forward.rt').read_text()
        app = Combined(src)
        self.assertNotIn('forward Lookup.get', app.emit())
        self.assertFalse(app.summary()['direct']['rows']['cached'])

    def test_local_callable_masks_effectful_function(self):
        src = CLOCK + READ + """
            fn local<F: Fn() -> u8>(read: &F) -> u8 { read() }
            fn nested() {
                { let read = || { 0 }; read(); }
                let read = read();
                use_value(read);
            }
        """
        program = Program(src)
        self.assertFalse(program.functions['local'].row)
        self.assertEqual(program.functions['nested'].row, {'Clock':False})
        self.assertIn('let read = read(rattle_scope_arg0)', program.emit())
        self.assertIn('let read = || { 0 }; read();', program.emit())

    def test_shadowed_callback_import(self):
        dep = Program(CLOCK + READ, 'lib')
        src = """use lib::read as fetch;
            fn apply<F: Fn() -> u8>(f: &F) -> u8 { f() }
            fn quiet() -> u8 { let fetch = || { 0 }; apply(&fetch) }"""
        program = Program(src, 'app', [dep.summary()])
        self.assertFalse(program.functions['quiet'].row)
        self.assertEqual(program.emit(), src)

    def test_forward_to_outer(self):
        src = (CASES/'forward.rt').read_text()
        program = Program(src)
        rows = program.summary()['rows']
        self.assertEqual(rows['reverse'], {'Right':True, 'Left':True})
        self.assertEqual(rows['delegate'], {'Right':True})
        self.assertEqual(rows['early'], {'Left':True})
        self.assertFalse(rows['main'])
        self.assertIn('pair(rattle_scope_arg1, rattle_scope_arg0)', program.emit())
        self.assertIn('delegate(rattle_scope_1)', program.emit())
        with self.assertRaisesRegex(Diagnostic, 'exclusive handler'):
            Program(src.replace('Left => &mut a','Left => &a'))

    def test_forward_type_and_duplicate(self):
        source = ('effect Buffer<T> { fn read() -> T; } '
                  'instance A: Buffer<u8>; instance B: Buffer<u16>; ')
        with self.assertRaisesRegex(Diagnostic, 'incompatible forwarding'):
            Program(source+'fn f(){ handle { perform A.read() } with { A => forward B } }')
        with self.assertRaisesRegex(Diagnostic, 'duplicate handler'):
            Program(source+'fn f(){ handle { } with { A => forward A, A => forward A } }')
        with self.assertRaisesRegex(Diagnostic, 'invalid forwarding target'):
            Program(source+'fn f(){ handle { } with { A => forward Missing } }')
        with self.assertRaisesRegex(Diagnostic, 'unhandled A'):
            Program(source+'fn main(){ handle { perform A.read() } with { A => forward A } }')

    def test_mutable(self):
        src = (CASES/'instances.rt').read_text()
        p = Program(src)
        self.assertEqual(p.functions['copy'].row,{'Source':False,'Destination':True})
        with self.assertRaisesRegex(Diagnostic,'exclusive handler'):
            Program(src.replace('&mut destination','&destination'))

    def test_operation(self):
        with self.assertRaisesRegex(Diagnostic,'unknown operation'):
            Program(CLOCK + READ.replace('now','other'))

    def test_duplicate(self):
        with self.assertRaisesRegex(Diagnostic,'duplicate handler'):
            Program(CLOCK + READ + 'fn main(){handle {read()} with {Clock=>a,Clock=>b}}')

    def test_external(self):
        lib = Program((CASES/'provider.rt').read_text(),'provider')
        client = Program((CASES/'client.rt').read_text(),'app',[lib.summary()])
        self.assertEqual(client.functions['read'].row,{'provider::Tap':False})
        self.assertEqual(client.functions['main'].row,{})

    def test_contract_and_literals(self):
        src = r'''fn a(x: u8) -> u8
            ensures { result ≡ x }
            effects {}
        {
            /* perform Clock.now() /* nested */ */
            let name = r#"handle { read() } with { Clock => c }"#;
            x
        }'''
        self.assertEqual(Program(src).emit(),src)

    def test_generic_callback_substitution(self):
        dep = Program((CASES/'middleware.rt').read_text(), 'middleware').summary()
        source = (CASES/'tails.rt').read_text()
        program = Program(source,'app',[dep])
        summary = program.summary()
        self.assertEqual(summary['rows']['via'], {'middleware::Log':False})
        self.assertEqual(summary['rows']['routed'], {'Left':False, 'Right':False})
        forwarded, partial, closed = summary['applications']
        self.assertEqual(forwarded['required'], dict(handlers={'middleware::Log':False},
                                                     parameters=[1,2], opaque=[]))
        self.assertEqual(partial['required'], dict(handlers={'Left':False,'Right':False},
                                                   parameters=[], opaque=[]))
        self.assertEqual(closed['required'], dict(handlers={}, parameters=[], opaque=[]))
        self.assertEqual(forwarded['arguments']['1'], dict(kind='parameter', position=1))
        self.assertEqual(partial['arguments']['2']['residual'], {'Right':False})
        self.assertEqual(closed['arguments']['1']['residual'], {})
        self.assertIn('|rattle_scope_p0|', program.emit())
        self.assertNotIn('rattle_scope_p0: V', program.emit())
        with self.assertRaisesRegex(Diagnostic, 'unhandled Right'):
            Program(source.replace('Right => &right,', ''),'app',[dep])

    def test_bound_function_values(self):
        dep = Program((CASES/'pair.rt').read_text(), 'pair').summary()
        app = Program((CASES/'aliases.rt').read_text(), 'app', [dep])
        call, = app.summary()['applications']
        self.assertEqual(call['required']['handlers'], {'Local':False, 'Backup':False})
        self.assertEqual(app.emit().count('let a = (|| { first('), 1)
        app.functions['compare'].row.clear()
        with self.assertRaisesRegex(Diagnostic, 'cannot supply callback'):
            app.summary()

    def test_same_open_variable_and_closed_argument(self):
        src = CLOCK + READ + """
            fn apply<F: Fn() -> u8, G: Fn() -> u8>(f: &F, g: &G) { f(); g(); }
            fn forward<F: Fn() -> u8>(a: &F) {
                let other = a;
                apply(a, other);
                apply(other, &read);
            }"""
        one, both = Program(src).summary()['applications']
        self.assertEqual(one['required'], dict(parameters=[0], handlers={}, opaque=[]))
        self.assertEqual(both['required'], dict(parameters=[0], handlers={'Clock':False}, opaque=[]))

    def test_opaque_callback_is_not_a_known_empty_row(self):
        src = 'fn invoke<F: Fn()>(f: &F) { f() } fn test() { let f = || {}; invoke(&f) }'
        call = Program(src).summary()['applications'][0]
        self.assertEqual(call['arguments']['0'], {'kind':'opaque'})

    def test_exclusive_callback_row(self):
        dep = Program((CASES/'middleware.rt').read_text(), 'middleware').summary()
        app = Program((CASES/'exclusive.rt').read_text(),'app',[dep])
        self.assertEqual(app.functions['drain'].row, {'A':True,'B':True})
        self.assertEqual(app.summary()['applications'][0]['arguments']['0']['residual'], {'A':True})

    def test_higher(self):
        p = Program((CASES/'higher.rt').read_text())
        self.assertEqual(p.summary()['callbacks']['traced'], {'0':'Fn'})
        self.assertEqual(p.functions['run'].row,{'Clock':False})
        self.assertEqual(p.functions['main'].row,{})
        self.assertIn('traced(&(|| { read(rattle_scope_arg0) })',p.emit())

    def test_import_alias(self):
        lib = Program((CASES/'provider.rt').read_text(),'provider')
        client = Program('use provider::inspect as go; fn relay(){ go(0); }','client',[lib.summary()])
        self.assertEqual(client.functions['relay'].row,{'provider::Tap':False})

    def test_abi_before_qualification(self):
        lib = Program(CLOCK + READ, 'aaa')
        provider = Program('effect B { fn touch(); } fn run(){ aaa::read(); perform B.touch(); }',
                           'zzz',[lib.summary()])
        client = Program('fn test(){ zzz::run(); }','app',[lib.summary(),provider.summary()])
        # At the provider B sorts before aaa::Clock, but the consumer's
        # aaa::Clock sorts before zzz::B. Both happen to be shared.
        self.assertIn('zzz::run(rattle_scope_arg1, rattle_scope_arg0)',client.emit())

    def test_reject_ambiguous_import(self):
        dep = Program(CLOCK+READ,'clock').summary()
        with self.assertRaisesRegex(Diagnostic,'ambiguous scoped name'):
            Program('use clock::read; fn read() {}','app',[dep])
        with self.assertRaisesRegex(Diagnostic,'duplicate dependency'):
            Program('','app',[dep,dep])

    def test_collision(self):
        with self.assertRaisesRegex(Diagnostic, 'reserved token'):
            Program('fn a(rattle_scope_1: u8) {}')


if __name__ == '__main__':
    unittest.main()
