# SPDX-License-Identifier: Apache-2.0
"""Exercise the suspension audit against real compiler projections."""
from pathlib import Path
import argparse
import subprocess
import tempfile

from mir import COMMON, ROOT
from combined import Program
from frames import allocation, check_frames, read_mir, runtime
from resolution import extract

HERE = Path(__file__).resolve().parent


def run(folder, storage):
    source = ROOT/'effects/resumable/src/lib.rt'
    output = folder/'projection'
    common = ['--crate-name', 'resumable', *COMMON[2:]]
    header, code = folder/'resumable.rti', folder/'resumable.rtc'
    subprocess.run(['build/effects', 'interface', *common, '--output', header,
                    '--codegen-output', code, source], cwd=ROOT, check=True)
    extract(ROOT, common, source, output)
    targets = runtime(read_mir(output)[0])
    args = [*COMMON, '--interface', header, '--codegen-interface', code]

    def project(text):
        source = folder/'app.rt'
        source.write_text(text)
        extract(ROOT, args, source, output)

    for name in 'answers capture cleanup forward generator hygiene instances nested search transfer mixed'.split():
        path = HERE if name == 'mixed' else HERE.parent/'resumable'
        program = Program((path/f'{name}.rt').read_text())
        original = program.emit()
        project(original)
        check_frames(program, output, targets.copy(), {})
        print('PASS', name, flush=True)

    def reject(mutant, reason, *missing):
        project(mutant)
        try:
            check_frames(program, output, targets.copy(), {})
        except ValueError as error:
            if any(fragment not in str(error) for fragment in (reason, *missing)):
                raise
            print('PASS rejected', reason, *missing)
        else:
            raise AssertionError(f'accepted mutant: {reason} {missing}')

    for before, after, route in [
        ('rattle_scope_arg0.request(()).await', '41u8', 'poll request'),
        ('Clock::now(rattle_direct_arg0)', '1u8', 'direct app::Clock::now'),
        ('sum(rattle_direct_arg0, rattle_scope_arg0).await', '42u16', 'finish app::sum'),
    ]:
        assert original.count(before) == 1
        reject(original.replace(before, after), 'routes disagree', route)

    program = Program((HERE.parent/'resumable/input.rt').read_text())
    original = program.emit()
    project(original)
    report = check_frames(program, output, targets.copy(), {})
    assert set(report['frames']) == {'app::parse'}
    assert report['elided']['app::read']['child'] == 'request'
    reject(original.replace('fn read(', 'async fn read(')
           .replace('impl ::core::future::Future<Output = u8> + ::core::ops::Drop', 'u8')
           .replace('.request(())', '.request(()).await'), 'without a coroutine frame')
    reject(original.replace('read(rattle_scope_arg0).await', 'rattle_scope_arg0.request(()).await'),
           'routes disagree', 'app::read')

    if not storage:
        return
    libs = 'core os access global alloc heap std'.split()
    args = [*COMMON[:5], ','.join(libs), *COMMON[6:]]
    for lib in libs[1:]:
        base = f'bazel-bin/library/{lib}/{lib}'
        args.extend(['--interface', base+'.rti', '--codegen-interface', base+'.rtc'])
    args.extend(['--interface', header, '--codegen-interface', code])
    allocation(folder, targets)
    # Also box a non-recursive edge so omitting the pin still type checks.
    src = (HERE.parent/'resumable/recursive.rt').read_text()
    program = Program(src + 'fn indirect(x: u8) -> u8 { boxed lookup(x) }')
    original = program.emit()
    project(original)
    report = check_frames(program, output, targets.copy(), {})
    assert set(report['frames']) == {'app::descend', 'app::indirect'}
    assert set(report['elided']) == {'app::visit', 'app::lookup'}
    call = 'lookup(x, rattle_scope_arg0)'
    reject(original.replace(f'::alloc::boxed::Box::pin({call})', call), 'routes disagree',
           'Box::pin', 'poll PinBox', 'finish PinBox')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--storage', action='store_true', help='also test pinned allocation with std')
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp), parser.parse_args().storage)
