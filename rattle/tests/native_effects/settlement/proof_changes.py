#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Rebuild the opaque cases and compare individual generated answers by content."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

import study


def hashes(checker, root, suspended, names):
    caches = ['bazel-bin/bazel/checked_linux_logic',
              'bazel-bin/library/core/core.contracts.cache',
              'bazel-bin/library/core/core.theorem.cache']
    if suspended:
        caches.extend([root/'resumable/resumable.contracts.cache',
                       root/'resumable/resumable.theorem.cache'])
    caches.extend([root/'app/app.theorem.cache', root/'checked/app.cache'])
    show = []
    for file in sorted((root/'app/app.theorem.cache').glob('Rattle-app-crate-answers*.oantt')):
        lines = file.read_bytes().splitlines()
        module, = [line.removeprefix(b'--@ module ').decode() for line in lines if line.startswith(b'--@ module ')]
        interface, = [json.loads(line.removeprefix(b'--@ interface ')) for line in lines
                      if line.startswith(b'--@ interface ')]
        for entry in interface['exports']:
            show.extend(['--show', module + '.' + entry['spelling']])
    cmd = [checker, '--kernel', 'new', '--hashes', '-j', '2', '--process-memory', '9GiB',
           '--step-limit', '400000000000', '--memory-limit', '256GiB', '--arena-nodes', '4000000000',
           '--allow-native-ext', 'nat,char,string', '--allow-axioms', 'Prim.Axiom.lem,Prim.Axiom.ac',
           '--show', 'Program.theorem', *show, *caches]
    listing = root/'listing'
    with listing.open('w') as stream, subprocess.Popen(cmd, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True) as proc:
        for line in proc.stdout:
            if not line.startswith('-- content hash of "'):
                stream.write(line)
    if proc.returncode:
        raise RuntimeError(listing.read_text()[-1600:])
    return parse(listing, names)


def parse(listing, names):
    answers = {}
    with listing.open() as stream:
        for line in stream:
            match = re.fullmatch(r'-- content hash of the statement of "Rattle-app-crate-answers(?:[.][^"]+)?[.]([^".]+)": '
                                 r'([0-9a-f]{64}); .*', line.rstrip())
            if match and match[1] in names:
                key = match[1]
                if key in answers:
                    raise ValueError(f'duplicate statement for {key}')
                answers[key] = match[2]
    if sorted(answers) != names:
        raise ValueError(f'unmatched answers: {set(names) ^ set(answers)}')
    return answers


def measure(report, output):
    data = json.loads(report.read_text())
    if not data['complete'] or not data['opaque'] or output.exists():
        raise ValueError('choose a completed opaque run and a fresh output')
    checker = Path(os.environ.get('ANTT_CORE', 'build/cargo/release/antt-core'))
    result = dict(kernel='new', checker=study.digest(checker), stages=[])
    for stage in data['stages']:
        number = stage['stage']
        current = {}
        result['stages'].append(current)
        for kind in ['ordinary', 'effects', 'async_control']:
            if kind not in stage:
                continue
            print(number, kind, flush=True)
            with tempfile.TemporaryDirectory() as temp:
                work = Path(temp)
                built = study.build(work, kind, number, work/'exe', True)
                for key in ('source_sha256', 'binary_sha256', 'answers'):
                    if built[key] != stage[kind][key]:
                        raise ValueError(f'changed {key} in {number} {kind}')
                current[kind] = dict(binary_sha256=built['binary_sha256'],
                                     answers=hashes(checker, work/'out', kind == 'effects' and number >= 4,
                                                    built['answers']))
                output.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
    result['complete'] = True
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    measure(args.report, args.output)
