# SPDX-License-Identifier: Apache-2.0
"""Mutate valid emitted Rattle, then independently check its resolved calls."""
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'compiler/cli/scoped'))
from lower import Program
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


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp))
        callbacks(Path(tmp))
