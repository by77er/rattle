# SPDX-License-Identifier: Apache-2.0
"""Compare a checked --core --suspend build with the explicit coroutine."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile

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

    # Each altered program goes through the compiler again. The first two
    # should type check normally and be rejected only by packed comparison.
    different = 'different MIR function app::combine::future::impl-Future::poll'
    for label, before, after, reason in [
        ('payload', 'let second = next(first,', 'let second = next(*slot,', different),
        ('committed reply', '*slot = second;', '*slot = first;', different),
        ('reply type', 'Some(n != 0)', 'Some(n)', 'expected `bool`, found `u8`'),
        ('port order', 'rattle_scope_2_borrow, rattle_scope_1_borrow',
         'rattle_scope_1_borrow, rattle_scope_2_borrow', 'expected `&mut Port<u8, bool>`'),
    ]:
        original = src.read_text()
        require(original.count(before) == 1, 'stale mutation ' + label)
        mutant, output = tmp/'candidate.rt', tmp/'bad.txt'
        mutant.write_text(original.replace(before, after))
        result = subprocess.run([*command, '--output', output, mutant],
                                cwd=ROOT, capture_output=True, text=True)
        require(result.returncode and reason in result.stderr and not output.exists(),
                'unexpected result for ' + label + ': ' + result.stderr)
        print('PASS rejected', label)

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
        try:
            check(damaged, rt)
        except ValueError as error:
            if str(error) != reason:
                raise
            print('PASS detected', reason)
        else:
            raise AssertionError('missed ' + reason)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as folder:
        compare(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), Path(folder))
