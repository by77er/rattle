# SPDX-License-Identifier: Apache-2.0
"""Exercise the suspension audit against real compiler projections."""
from pathlib import Path
import subprocess
import tempfile

from mir import COMMON, ROOT
from combined import Program
from frames import check_frames, read_mir, runtime
from resolution import extract

HERE = Path(__file__).resolve().parent


def run(folder):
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

    for name in 'answers capture cleanup forward generator instances nested search transfer mixed'.split():
        path = HERE if name == 'mixed' else HERE.parent/'resumable'
        program = Program((path/f'{name}.rt').read_text())
        original = program.emit()
        project(original)
        check_frames(program, output, targets.copy(), {})
        print('PASS', name, flush=True)

    for before, after, route in [
        ('rattle_scope_arg0.request(()).await', '41u8', 'poll request'),
        ('Clock::now(rattle_direct_arg0)', '1u8', 'direct app::Clock::now'),
        ('sum(rattle_direct_arg0, rattle_scope_arg0).await', '42u16', 'finish app::sum'),
    ]:
        assert original.count(before) == 1
        project(original.replace(before, after))
        try:
            check_frames(program, output, targets.copy(), {})
        except ValueError as error:
            if 'routes disagree' not in str(error) or route not in str(error):
                raise
            print('PASS rejected missing', route)
        else:
            raise AssertionError(f'accepted missing {route}')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp))
