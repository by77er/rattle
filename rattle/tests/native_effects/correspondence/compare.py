# SPDX-License-Identifier: Apache-2.0
"""Compare a checked --core --suspend build with the explicit coroutine."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile

from captures import DROP, INNER, OUTER, POLL, TEST, check_captures
from states import check, require


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
CORE = ['--threads', '1', '--library-crates', 'core',
        '--interface', 'bazel-bin/library/core/core.rti',
        '--codegen-interface', 'bazel-bin/library/core/core.rtc']


def compare(tool, build, tmp):
    runtime = tmp/'runtime.ir'
    subprocess.run(['bazel-bin/compiler/cli/requests/requests', 'mir', '--crate-name', 'resumable',
                    *CORE, '--output', runtime, ROOT/'effects/resumable/src/lib.rt'],
                   cwd=ROOT, check=True)
    deps = build/'resumable'
    src = build/'app/src/nested.rt'
    report = json.loads((build/'app/frames.json').read_text())
    require(report['frames']['app::combine']['ports'] == {'Gate.enter':1, 'Sequence.next':2},
            'unexpected hidden port order')
    command = [tool, HERE/'ordinary.rt', 'mir', '--crate-name', 'app', *CORE,
               '--interface', deps/'resumable.rti', '--codegen-interface', deps/'resumable.rtc']
    dump = tmp/'app.mir.txt'
    subprocess.run([*command, '--output', dump, src], cwd=ROOT, check=True)
    print('PASS packed declarations and functions match ordinary Rattle')
    text, rt = dump.read_text(), runtime.read_text()
    for state in check(text, rt):
        print('PASS', json.dumps(state))

    print('PASS closure captures', json.dumps(check_captures(text, rt)))

    # Each altered program goes through the compiler again. The first two
    # should type check normally and be rejected only by packed comparison.
    different = 'different MIR function app::combine::future::impl-Future::poll'
    original = src.read_text()
    mutant, output = tmp/'candidate.rt', tmp/'bad.txt'
    for label, before, after, reason in [
        ('payload', 'let second = next(first,', 'let second = next(*slot,', different),
        ('committed reply', '*slot = second;', '*slot = first;', different),
        ('reply type', 'Some(n != 0)', 'Some(n)', 'expected `bool`, found `u8`'),
        ('port order', 'rattle_scope_2_borrow, rattle_scope_1_borrow',
         'rattle_scope_1_borrow, rattle_scope_2_borrow', 'expected `&mut Port<u8, bool>`'),
    ]:
        require(original.count(before) == 1, 'stale mutation ' + label)
        mutant.write_text(original.replace(before, after))
        result = subprocess.run([*command, '--output', output, mutant],
                                cwd=ROOT, capture_output=True, text=True)
        require(result.returncode and reason in result.stderr and not output.exists(),
                'unexpected result for ' + label + ': ' + result.stderr)
        print('PASS rejected', label)

    # Give each well-typed capture mutant to both sides too. Packed comparison
    # then succeeds, so only the independent source-role checks can catch it.
    exchanged = (original.replace('let mut slot = 7;', 'let mut slot = 7u8;')
                 .replace('combine(&mut slot,', 'combine(&mut count,')
                 .replace('count = count.saturating_add', 'slot = slot.saturating_add'))
    for mutant_text, function, reason in [
        (exchanged, TEST, 'wrong closure-3 captures'),
        (original.replace('if stop {', 'if !stop {'), TEST+'::closure-2::FnMut::call_mut',
         'wrong stop condition'),
        (original.replace('saturating_add(1)', 'saturating_add(2)'), TEST+'::closure-4::FnMut::call_mut',
         'wrong counter write'),
    ]:
        mutant.write_text(mutant_text)
        result = subprocess.run([*command, '--output', output, mutant],
                                cwd=ROOT, capture_output=True, text=True)
        require(result.returncode and result.stderr.strip() == 'different MIR function '+function
                and not output.exists(), 'unexpected capture mutation result: '+result.stderr)
        same = [tool, mutant, *command[2:]]
        subprocess.run([*same, '--output', dump, mutant], cwd=ROOT, check=True)
        reject_projection(check_captures, dump.read_text(), rt, reason)

    # Exercise the independent state reader on deliberately damaged text.
    # These are not compiler outputs and never enter the proof or native run.
    drop_name = 'resumable::impl-Port-Q-R::request::future::impl-Drop::drop'
    drop_id = next(line.split()[1] for line in rt.splitlines()
                   if line.startswith('fn\t') and line.endswith('\t'+drop_name))
    for before, after, reason in [
        ('hash: '+drop_id, 'hash: 0', 'drop selects wrong child'),
        ('Label(2)', 'Label(1)', 'wrong resume labels'),
        ('Constant(Int(U32), 2))', 'Constant(Int(U32), 1))', 'wrong next state'),
        ('Field(0, 5)', 'Field(0, 4)', 'unexpected spill field or type'),
        ('Field(0, 6)', 'Field(0, 5)', 'incorrect live fields'),
    ]:
        marker = text.index('app::combine::future::impl-Future::poll')
        # For the child pointer, corrupt the resume block, not the initialization.
        if reason == 'incorrect live fields':
            marker = text.index('Label(1)', marker)
        damaged = text[:marker] + text[marker:].replace(before, after, 1)
        reject_projection(check, damaged, rt, reason)

    port = next(line.split()[1] for line in rt.splitlines()
                if line.endswith('\tresumable::Port::impl-Drop::drop'))
    for owner, start, before, after, reason in [
        (INNER+POLL, 'Label(0)', ', 0, 2))', ', 0, 1))', 'wrong combine loans'),
        (OUTER+POLL, 'Label(0)', 'Field(0, 4)', 'Field(0, 3)', 'wrong stored child'),
        (OUTER+POLL, 'Label(1)', 'Field(0, 3)', 'Field(0, 2)', 'wrong restored storage'),
        (OUTER+DROP, 'Switch(', 'hash: '+port, 'hash: '+drop_id, 'wrong wrapper child or cleanup order'),
    ]:
        marker = text.index(start, text.index(' '+owner+' Function'))
        damaged = text[:marker] + text[marker:].replace(before, after, 1)
        reject_projection(check_captures, damaged, rt, reason)


def reject_projection(reader, dump, runtime, reason):
    try:
        reader(dump, runtime)
    except ValueError as error:
        if str(error) != reason:
            raise
        print('PASS detected', reason)
    else:
        raise AssertionError('missed ' + reason)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as folder:
        compare(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), Path(folder))
