#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Bind both texts of forward.rt to the same closed cache program."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
TESTS = HERE.parents[2]
ROOT = TESTS.parents[1]
ORIGINAL = TESTS / 'resumable/forward.rt'


def modules(original: str, emitted: str):
    witness = f'''-- SPDX-License-Identifier: Apache-2.0
from TreeBudget.SourceText use Pair, derive, one, two, twenty

abbrev pub checked : Pair {json.dumps(original)} {json.dumps(emitted)}
checked = derive record {{ a = one; b = two; c = one; key = one; value = twenty }}
'''
    return {'SourceText': (HERE / 'SourceText.antt').read_text(),
            'SourceWitness': witness,
            'SourceExecution': (HERE / 'SourceExecution.antt').read_text()}


def write(root, files):
    mounts = dict(std=str(ROOT / 'antt/lib'), native=str(ROOT / 'antt/lib/native'))
    (root / 'antt-project.json').write_text(json.dumps({
        'name': 'TreeBudget', 'mounts': mounts, 'native-extensions': ['nat', 'char', 'string']}))
    src = root / 'src'
    src.mkdir(exist_ok=True)
    for name, text in files.items():
        (src / f'{name}.antt').write_text(text)
    (src / 'Lib.antt').write_text(''.join(f'pub mod {name}\n' for name in files))


def check(root):
    return subprocess.run([os.environ.get('ANTT', ROOT / 'build/antt'), 'check', '-j', '1', root / 'src'],
                          env=dict(os.environ, ANTT_CACHE_DIR=str(root / 'cache')),
                          capture_output=True, text=True)


def controls(original, emitted):
    texts = {
        'stale_key': (original.replace('fetch(2)', 'fetch(1)'), emitted),
        'stale_answer': (original, emitted.replace('Route::Reply(20)', 'Route::Reply(2)')),
        'wrong_receiver': (original, emitted.replace('add(rattle_scope_site1_ref)', 'add(rattle_scope_arg0)')),
        'lost_reason': (original, emitted.replace('::Some(e)) => return', '::None) => return')),
        'wrong_cancel': (original, emitted.replace('Route::Cancel', 'Route::Forward(id)')),
    }
    proof = """from TreeBudget.SourceText use Pair, derive, one, two, twenty
from std.Bool use false, true
from std.Path use refl, ◌≡◌
from std.Option use none, some
use TreeBudget.SourceExecution as X

pub forwarded_twice : X.quantity false false ≡ 4
forwarded_twice = refl

pub wrong_layer : (X.run true false).0 ≡ none
wrong_layer = refl

pub leaked_reply : (X.run false true).0 ≡ some none
leaked_reply = refl

pub continued : (X.run false true).1.0 ≡ (2, 1)
continued = refl
"""
    for name, pair in texts.items():
        witness = modules(*pair)['SourceWitness'].split('abbrev pub ')[1]
        proof += '\npub ' + witness.replace('checked', name)
    return proof, [*texts, 'forwarded_twice', 'wrong_layer', 'leaked_reply', 'continued']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mutations', action='store_true')
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT / 'compiler/cli/scoped'))
    from combined import LocalProgram
    original = ORIGINAL.read_bytes().decode()
    emitted = LocalProgram(original, 'app').emit()
    files = {'Continuations': (TESTS / 'semantics/src/Continuations.antt').read_text(),
             **modules(original, emitted)}
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        write(root, files)
        r = check(root)
        if r.returncode:
            raise ValueError(r.stdout + r.stderr)
        print('PASS both texts, cache resumption, forwarding, inner and outer cancellation, counters and charges')

        if args.mutations:
            bad, names = controls(original, emitted)
            write(root, {**files, 'SourceInvalid': bad})
            r = check(root)
            log = r.stdout + r.stderr
            if (not r.returncode or log.count('TypeMismatch:') != len(names)
                    or not all('TypeMismatch: in `' + name + '`' in log for name in names)):
                raise ValueError('unexpected diagnostics\n' + log)
            print('PASS rejected ' + ', '.join(names))


if __name__ == '__main__':
    main()
