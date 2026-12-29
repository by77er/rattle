#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Exercise real linear and conditional drop layouts without scoped syntax."""
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT/'compiler/cli/requests'))
from calls import standalone
from enforce import build, HERE, linux_logic
import frame_binding
import frame_methods


def check(work):
    _, theorems = build(work, [('app', Path(__file__).with_suffix('.rt'))], ['core'], bind_frames=True)
    module = work/'Lib.antt'
    proof = standalone([work/'app.ir'], bind_frames=True)
    typed = work/'app.frames'
    records = frame_binding.frames(typed.read_text())
    linear, = [f for f in records.values() if f['frame'][0][3] == '-']
    guarded, = [f for f in records.values() if f['flag']]
    assert len(records) == 3
    assert f"pub linear_{linear['frame'][0][1]}" in proof
    assert f"pub cancel_storage_{guarded['frame'][0][1]}" in proof
    assert any(kind == 'spill' and local >= len(guarded['var'])+2
               for _, _, _, homes in frame_binding.layout(guarded).values()
               for kind, local, _ in homes)
    module.write_text(proof)
    subprocess.run(['bash', HERE/'verdict.sh', work/'app', module, '--threads', '1',
                    '--crate-name', 'app', *linux_logic(), *theorems], cwd=ROOT, check=True)
    print('PASS linked linear absence and conditional flag storage')
    bad = work/'bad.frames'
    expected = linear['frame'][0][-1]
    bad.write_text(typed.read_text().replace('\t'+expected+'\n','\t0\n'))
    assert bad.read_text() != typed.read_text()
    try:
        frame_methods.check(ROOT, [bad])
    except ValueError as error:
        if 'drop_' not in str(error):
            raise
    else:
        raise AssertionError('unchecked linear method identity')
    print('PASS rejected a substituted linear drop method ID')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp))
