#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Recheck a completed focused emitter proof and its dependency contracts."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess

from verify import ROOT, STEPS, digest

EMITTER = ('at_await', 'suspend', 'resume_at', 'suspend_at', 'cancel', 'drop_body')
THEOREMS = re.compile(r'^sealed "(Rattle-lower-crate-theorems(?:\.piece\x27[0-9]+)?\.emitter-frame-(\w+))"')


def names(antt, folder):
    found = {}
    for module in sorted(folder.glob('Rattle-lower-crate-theorems*.oantt')):
        with subprocess.Popen([antt, 'print', module], text=True, stdout=subprocess.PIPE) as process:
            for line in process.stdout:
                match = THEOREMS.match(line)
                if match and match[2] in EMITTER:
                    if match[2] in found:
                        raise ValueError(f'duplicate theorem for {match[2]}')
                    found[match[2]] = match[1]
            if process.wait():
                raise ValueError(f'cannot read {module}')
    if found.keys() != set(EMITTER):
        raise ValueError(f'missing proofs for {sorted(set(EMITTER) - found.keys())}')
    return [found[fn] for fn in EMITTER] + [
        'Rattle-lower-crate-link.theorem', 'Rattle-lower-crate-typing.is_its_table']


def recheck(folder, threads, memory):
    folder = folder.resolve(strict=True)
    for step in STEPS:
        print(step, digest(folder / ('lower.' + step)), flush=True)
    args = json.loads((folder / 'typing.json').read_text())
    dependencies = [v + '.cache' for k, v in zip(args, args[1:]) if k == '--contracts']
    caches = [args[args.index('--checked-logic') + 1], *dependencies]
    caches.extend(folder / f'lower.{step}.cache' for step in STEPS)
    for cache in caches:
        if not any((ROOT / 'bazel-rattle' / cache).glob('*.oantt')):
            raise ValueError(f'missing proof cache {cache}')
    antt = os.environ.get('ANTT', ROOT / 'build/antt')
    core = Path(os.environ.get('ANTT_CORE', ROOT / 'build/cargo/release/antt-core')).resolve()
    print('kernel binary', digest(core), flush=True)
    goals = names(antt, folder / 'lower.theorem.cache')
    command = [core, '--kernel', 'both', '--hashes', '-j', str(threads),
               '--step-limit', '400000000000', '--memory-limit', '256GiB',
               '--arena-nodes', '4000000000', '--process-memory', memory,
               '--allow-native-ext', 'nat,char,string', '--allow-axioms', 'Prim.Axiom.lem,Prim.Axiom.ac',
               *(arg for name in goals for arg in ('--show', name)), *caches]
    lines = []
    with subprocess.Popen(command, cwd=ROOT / 'bazel-rattle', text=True, stdout=subprocess.PIPE) as checker:
        for line in checker.stdout:
            if line.startswith(('kernel:', 'checked:', '-- content hash of the statement of ',
                                '-- it rests on ', 'passed')):
                lines.append(line.rstrip())
                print(lines[-1], flush=True)
        if checker.wait():
            raise SystemExit(checker.returncode)
    if (not {'kernel: new', 'kernel: proved', 'passed'} <= set(lines)
            or [line.split('"')[1] for line in lines if line.startswith('-- content hash')] != goals
            or sum(line.endswith('; axioms: none') for line in lines) != len(goals)):
        raise ValueError('incomplete or conditional kernel evidence')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--threads', type=int, default=1)
    parser.add_argument('--memory', default='6GiB')
    options = parser.parse_args()
    recheck(options.output, options.threads, options.memory)
