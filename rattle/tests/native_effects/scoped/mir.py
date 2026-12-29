# SPDX-License-Identifier: Apache-2.0
"""Mutate valid emitted Rattle, then independently check its resolved calls."""
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'compiler/cli/scoped'))
from lower import Program
import receivers
from resolution import extract, validate

SOURCE = """
effect Counter {
    fn count() -> u8;
    fn next() -> u8;
}
instance Primary: Counter;
instance Backup: Counter;
fn both() -> (u8, u8) {
    (perform Primary.count(), perform Backup.next())
}
fn relay() -> (u8, u8) { both() }
"""
COMMON = ['--crate-name', 'app', '--threads', '1', '--library-crates', 'core',
          '--interface', 'bazel-bin/library/core/core.rti',
          '--codegen-interface', 'bazel-bin/library/core/core.rtc']


def project(folder, generated):
    source, output = folder/'lib.rt', folder/'projection'
    source.write_text(generated)
    extract(ROOT, COMMON, source, output)
    return output.read_text().splitlines()


def reject(program, lines, label, reason, known=None):
    try:
        validate(program, lines, known or {}, {})
    except ValueError as error:
        if reason not in str(error):
            raise
        print('PASS rejected', label)
        return
    raise AssertionError(f'accepted {label}')


def run(folder):
    program = Program(SOURCE)
    original = program.emit()
    rows = project(folder, original)
    result = validate(program, rows, {}, {})
    assert len(result['sites']) == 2
    assert [s['parameter'] for s in result['sites']] == [1, 0]
    for label, before, after, reason in [
        ('wrong method', '::count(', '::next(', 'requests disagree'),
        ('wrong instance', '::count(rattle_scope_arg1)', '::count(rattle_scope_arg0)', 'requests disagree'),
        ('wrong forwarding', 'both(rattle_scope_arg0, rattle_scope_arg1)',
         'both(rattle_scope_arg1, rattle_scope_arg0)', 'call routes disagree'),
        ('extra site', '(Counter::count(', '{ Counter::count(rattle_scope_arg1); (Counter::count(',
         'requests disagree'),
    ]:
        assert original.count(before) == 1
        mutated = original.replace(before, after)
        if label == 'extra site':
            mutated = mutated.replace('arg0))', 'arg0)) }')
        # The actual compiler must accept the mutated source before the
        # independent identity check can reject its routing.
        reject(program, project(folder, mutated), label, reason)
    reject(program, rows, 'stale imported slot', 'changed identity',
           {'app::Counter::count': (0, 100)})
    reject(program, [*rows, 'op\tapp::Counter::next\t0\t100'],
           'ambiguous slot', 'ambiguous operation')


def callbacks(folder):
    source = """
effect Clock { fn now() -> u8; }
instance A: Clock;
instance B: Clock;
fn first() -> u8 { perform A.now() }
fn second() -> u8 { perform B.now() }
fn apply<F: Fn() -> u8, G: Fn() -> u8>(a: &F, b: &G) -> (u8, u8) { (a(), b()) }
fn call() -> (u8, u8) { apply(&first, &second) }
"""
    program = Program(source)
    original = program.emit()
    report = validate(program, project(folder, original), {}, {})
    assert [(s['target'], s['access']) for s in report['callbacks']] == [
        ('app::first', 'Fn'), ('app::second', 'Fn')]
    mutated = original.replace('second(rattle_scope_arg1)', 'first(rattle_scope_arg1)')
    assert mutated != original
    reject(program, project(folder, mutated), 'wrong callback', 'callback routes disagree')

    # Both closures still call their intended functions and type check, but
    # the second captures the first port. The request projection loses this.
    captured = original.replace('second(rattle_scope_arg1)', 'second(rattle_scope_arg0)')
    reject_capture(folder, program, original, captured, 'wrong closure environment')


def reject_capture(folder, program, original, changed, label):
    assert changed != original
    validate(program, project(folder, changed), {}, {})
    try:
        receivers.validate(program, changed)
    except ValueError as error:
        if 'receiver mismatch' not in str(error):
            raise
        print('PASS rejected', label)
        return
    raise AssertionError(f'accepted {label}')


def shadowing(folder):
    program = Program("""
effect Clock { fn now() -> u8; }
#[derive(Clone, Copy)]
struct Fixed { tick: u8 }
handler Clock for Fixed { fn now() -> u8 { self.tick } }
fn read() -> u8 { perform Clock.now() }
fn call() -> u8 {
    let a = Fixed { tick: 1 };
    let b = Fixed { tick: 2 };
    handle { handle { read() } with { Clock => &b } } with { Clock => &a }
}
""")
    original = program.emit()
    for before, after, label in [
        ('read(rattle_scope_2)', 'read(rattle_scope_1)', 'shadowed receiver'),
        ('rattle_scope_2 = &b', 'rattle_scope_2 = &a', 'wrong initializer'),
    ]:
        reject_capture(folder, program, original, original.replace(before, after), label)


def arguments(folder):
    sys.path.insert(0, str(ROOT / 'compiler/cli/requests'))
    import calls
    program = Program(SOURCE)
    rows = [line.split('\t') for line in project(folder, program.emit())]
    proof = calls.checks(rows, program.routes)
    assert proof.count('pub linked_receiver_') == 4
    for change in ['set v3 ?', 'set v3 v1.field', 'set v3 tag v1', 'kill v3',
                   'store v1 v3', 'forget', 'opaque']:
        # The target and arguments stay identical. Forgetting an overwrite
        # would incorrectly attribute the receiver to the incoming parameter.
        trace = [['fn', '2', 'app::relay'], ['fn', '3', 'app::both'],
                 ['arg', '2', '0', 'rattle_scope_arg0'], ['flow', '3', '0', 'body']]
        trace += [['flow', '2', '0', op] for op in
                  ['body', 'set v3 v0', change, 'call v4 3 v3 v1']]
        route = next(r for r in program.routes if r['function'] == 'relay' and r['slot'] == -2)
        try:
            calls.checks(trace, [route])
        except ValueError as error:
            if 'missing linked handler argument' not in str(error):
                raise
        else:
            raise AssertionError(f'followed stale receiver across {change}')
    try:
        calls.checks(rows, program.routes + program.routes[:1])
    except ValueError as error:
        if 'missing linked handler argument' not in str(error):
            raise
    else:
        raise AssertionError('reused the same operand for two source sites')
    print('PASS rejected stale and reused operand evidence')


def ordering(folder):
    sys.path.insert(0, str(ROOT / 'compiler/cli/requests'))
    import calls

    program = Program("""
effect Echo { fn echo(x: u8) -> u8; }
instance A: Echo;
instance B: Echo;
fn nested() -> u8 { perform A.echo(perform B.echo(0)) }
fn shared() -> (u8, u8) { (perform A.echo(1), perform B.echo(2)) }
fn peer() -> u8 { perform A.echo(3) }
fn sibling() -> (u8, u8) { (peer(), handle { peer() } with { A => forward B }) }
fn paired() -> ((u8, u8), (u8, u8)) {
    (shared(), handle { shared() } with { A => forward B, B => forward A })
}
fn reordered(t: bool) -> u8 {
    match t { false => perform A.echo(4), true => perform B.echo(5) }
}
""")
    emitted = program.emit()

    def proof(source):
        rows = [line.split('\t') for line in project(folder, source)]
        return calls.checks(rows, program.routes)

    # The inner operation runs first. A Boolean match visits true first
    # in MIR even though this function lists the false arm first.
    assert proof(emitted).count('pub linked_receiver_') == 13
    for label, edits in [
        ('sibling requests', [('arg0, 1)', 'arg1, 1)'), ('arg1, 2)', 'arg0, 2)')]),
        ('sibling calls', [('peer(rattle_scope_arg0)', 'peer(rattle_scope_arg1)'),
                           ('peer(rattle_scope_arg1)', 'peer(rattle_scope_arg0)')]),
        ('split arguments', [('shared(rattle_scope_arg0, rattle_scope_arg1)',
                              'shared(rattle_scope_arg0, rattle_scope_arg0)'),
                             ('shared(rattle_scope_arg1, rattle_scope_arg0)',
                              'shared(rattle_scope_arg1, rattle_scope_arg1)')]),
    ]:
        # Each individual slot still has the same multiset of origins.
        changed = emitted
        for start, before, after in sorted(((emitted.index(a), a, b) for a, b in edits), reverse=True):
            assert emitted.count(before) == 1
            changed = changed[:start] + after + changed[start + len(before):]
        try:
            proof(changed)
        except ValueError as error:
            if 'wrong call order' not in str(error):
                raise
            print('PASS rejected', label)
        else:
            raise AssertionError(f'accepted {label}')


def installed(folder):
    sys.path.insert(0, str(ROOT / 'compiler/cli/requests'))
    import calls
    src = Path(__file__).with_name('clock.rt').read_text()
    program = Program('// Unicode prefix λ\n' + src)
    emitted = program.emit()
    rows = [line.split('\t') for line in project(folder, emitted)]
    proof = calls.checks(rows, program.routes)
    assert proof.count('pub installed_receiver_') == 3
    assert proof.count('pub linked_receiver_') == 5
    local, other = [r for r in rows if r[0] == 'local' and r[4].startswith('rattle_scope_')]
    assert int(local[3]) == emitted.encode().index(local[4].encode())
    for label, new, reason in [
        ('character offset', [*local[:3], str(emitted.index(local[4])), local[4]], 'misplaced'),
        ('missing binding', None, 'misplaced'),
        ('duplicate local', [*local[:2], other[2], *local[3:]], 'ambiguous'),
    ]:
        changed = [row for row in rows if row != local]
        if new is not None:
            changed.append(new)
        try:
            calls.checks(changed, program.routes)
        except ValueError as error:
            if reason not in str(error):
                raise
        else:
            raise AssertionError(f'accepted {label}')
    print('PASS checked nested bindings and rejected stale declaration evidence')


def loops(folder):
    sys.path.insert(0, str(ROOT / 'compiler/cli/requests'))
    import calls
    import certify
    import policy

    program = Program(Path(__file__).with_name('loop.rt').read_text())
    lines = project(folder, program.emit())
    result = validate(program, lines, {}, {})
    assert [s['operation'] for s in result['sites']] == ['app::Clock::now']
    rows = [line.split('\t') for line in lines]
    proof = calls.checks(rows)
    assert 'entering_loop ∷' in proof
    reject(program, [line for line in lines if '\trequest ' not in line],
           'missing loop request', 'requests disagree')
    # The linked call proof sees one static site. Neither the default
    # estimator nor path diagnostics can price it as one dynamic request.
    root, = [int(row[1]) for row in rows if row[0] == 'fn' and row[2] == 'app::tick']
    op = 'app::Clock::now'
    try:
        certify.discover(rows, op, [root])
    except ValueError as error:
        if 'unsupported control flow' not in str(error):
            raise
    else:
        raise AssertionError('estimated loop as one request')
    try:
        policy.Program(folder/'projection').check('app::tick', op)
    except policy.Incomplete as error:
        if 'loop' not in str(error):
            raise
    else:
        raise AssertionError('priced opaque loop')
    print('PASS audited loop sites without inferring a bound')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp))
        callbacks(Path(tmp))
        shadowing(Path(tmp))
        arguments(Path(tmp))
        ordering(Path(tmp))
        installed(Path(tmp))
        loops(Path(tmp))
