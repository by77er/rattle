#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check interrupted clauses in C1 and probe both real lowering backends."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent
ROOT = SOURCE.parents[3]
sys.path.insert(0, str(SOURCE))
from parse import kernels
from stack import elaborate, need
from combined import Program, LocalProgram
from lower import Diagnostic


def replace(text, old, new):
    need(text.count(old) == 1, f'stale control {old!r}')
    return text.replace(old, new)


def model(work):
    src = work / 'src'
    src.mkdir()
    (work / 'antt-project.json').write_text(json.dumps({
        'name': 'Rattle',
        'mounts': {'std': str(ROOT / 'antt/lib'), 'native': str(ROOT / 'antt/lib/native')},
        'native-extensions': ['nat', 'char', 'string'],
    }))
    (src / 'Lib.antt').write_text('pub mod Continuations\npub mod Ledger\npub mod Unwind\npub mod Clause\n')
    (src / 'Continuations.antt').write_bytes(
        (SOURCE.parents[1] / 'semantics/src/Continuations.antt').read_bytes())
    (src / 'Ledger.antt').write_bytes((SOURCE / 'Ledger.antt').read_bytes())
    (src / 'Unwind.antt').write_bytes((HERE / 'Unwind.antt').read_bytes())
    path = src / 'Clause.antt'
    original = (HERE / 'Clause.antt').read_text()
    path.write_text(original)
    elaborate(work, check=True)
    for name, old, new in [
            ('interrupted', 'prefix ++ [ C.cleanup 2', 'prefix ++ [ C.canceled (authorize 7), C.cleanup 2'),
            ('abandoned', 'cleanup (clause ++ saved) s in', 'cleanup (saved ++ clause) s in'),
            ('fallback', '[ C.reply (authorize 7) 9', '[ C.canceled (authorize 7)'),
            ('charges', '7).1.1 ≡ 2 ×', '7).1.1 ≡ 1 ×'),
            ('crossed', 'lost (authorize 7),\n    original (C.cleanup 3', 'original (C.cleanup 3'),
            ('retained', 'original (C.canceled (limit 7)), original (C.cleanup 3',
             'original (C.canceled (limit 7)), lost (authorize 7), original (C.cleanup 3'),
            ('two_frames', 'lost (limit 7), lost (authorize 7)', 'lost (authorize 7), lost (limit 7)')]:
        path.write_text(replace(original, old, new))
        result = elaborate(work, capture_output=True, text=True)
        log = result.stdout + result.stderr
        need(result.returncode and 'TypeMismatch' in log and f'`{name}`' in log, log)
    path.write_text(original)
    elaborate(work, check=True)
    print('Rejected invented cancellation, reversed cleanup, lost fallback and refunded request')
    print('Rejected missing abandonment, false abandonment on fallback and reversed cut')
    cases = ['granted', 'interrupted', 'abandoned', 'fallback', 'charges', 'crossed', 'retained', 'two_frames']
    generic = ['source', 'conservative', 'same_key', 'balance', 'accounting']
    kernels(work, ['Rattle.Clause.' + key for key in cases] +
            ['Rattle.Unwind.' + key for key in generic])


def probe(work):
    source = (HERE / 'permit.rt').read_text()
    compiler = os.environ.get('RATTLE', 'build/effects')
    core = ['--threads', '1', '--library-crates', 'core',
            '--interface', 'bazel-bin/library/core/core.rti',
            '--codegen-interface', 'bazel-bin/library/core/core.rtc']
    subprocess.run([compiler, 'interface', '--crate-name', 'resumable', *core,
                    '--output', work / 'resumable.rti', '--codegen-output', work / 'resumable.rtc',
                    'effects/resumable/src/lib.rt'], cwd=ROOT, check=True)

    def mir(code, label):
        path = work / (label + '.rt')
        path.write_text(code)
        return subprocess.run([compiler, 'mir', '--crate-name', 'app', *core,
                               '--interface', work / 'resumable.rti',
                               '--codegen-interface', work / 'resumable.rtc',
                               '--output', work / (label + '.mir'), path],
                              cwd=ROOT, capture_output=True, text=True)

    # With a second visible request in the body, the handler would pass
    # the ordinary row check even if its operation arm went untranslated.
    primed = replace(source, '        handle {', '        let _visible = perform Risk.limit(0);\n        handle {')
    helper = replace(primed, 'fn settle(', 'fn lookup(n: u8) -> u8 { perform Risk.limit(n) }\nfn settle(')
    helper = replace(helper, 'perform Risk.limit(id)', 'lookup(id)')
    # Exit clauses run after the inner handler has been removed. This is
    # a different ordering, used only to test that it remains available.
    after = replace(source, 'perform Risk.limit(id)', 'id')
    after = replace(after, '            },', '''            },
            return _ => perform Risk.limit(ticket) as u16,
            cancel => 0u16,''')
    after = replace(after, 'Option<Option<u16>>', 'Option<u16>')
    after = replace(after, 'Some(Some(41))', 'Some(40)')
    for name, backend in [('coroutine', Program), ('local', LocalProgram)]:
        for text in (source, primed):
            try:
                backend(text).emit()
            except Diagnostic as err:
                need('cannot suspend for Risk.limit inside an operation clause' in str(err), str(err))
            else:
                raise ValueError('accepted an untranslated suspension in a callback')
        result = mir(backend(helper).emit(), name + '-helper')
        need(result.returncode and 'this call takes 2 arguments, but has 1' in result.stderr
             and 'lookup(id)' in result.stderr, result.stderr)
        result = mir(backend(after).emit(), name + '-exit')
        need(not result.returncode, result.stderr)
        print(name, 'explicit requests rejected, helper failed MIR, return arm passed MIR')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        probe(work)
        model(work)
