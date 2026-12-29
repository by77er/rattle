#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Run the compiler/lower contracts, focused emitter theorem and MIR typing actions."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import time

ROOT = Path(__file__).resolve().parents[5]
STEPS = ('contracts', 'theorem', 'typing')


def digest(path):
    with path.open('rb') as stream:
        result = sha256()
        while chunk := stream.read(1 << 20):
            result.update(chunk)
        return result.hexdigest()


def actions(path):
    by_step = {}
    for action in json.loads(path.read_text())['actions']:
        argv = action.get('arguments', [])
        if (len(argv) < 4 or argv[1] not in STEPS or argv[2:4] != ['--crate-name', 'lower']
                or '--tests' in argv):
            continue
        step = argv[1]
        forbidden = {'--trial', '--no-callees', '--unproved-module', '--only', '--records',
                     '--sliced', '--axiom'}
        if forbidden.intersection(argv):
            raise ValueError(f'unexpected proof selection or assumptions in {step}')
        if step in by_step:
            raise ValueError(f'ambiguous {step} action')
        by_step[step] = argv
    if set(by_step) != set(STEPS):
        raise ValueError(f'expected three lower actions, got {list(by_step)}')
    return by_step


def run(opt):
    project = ROOT / 'bazel-rattle'
    compiler = opt.compiler.resolve(strict=True)
    print('compiler', digest(compiler), flush=True)
    commands = actions(opt.query)
    out = opt.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    files = {}
    for step in STEPS:
        cmd = commands[step]
        cmd[0] = str(compiler)
        cmd[cmd.index('--threads') + 1] = str(opt.threads)
        i = cmd.index('--output') + 1
        suffix = 'compiler/lower/lower.' + step
        if not cmd[i].endswith('/' + suffix):
            raise ValueError(f'unexpected output {cmd[i]}')
        root = cmd[i][:-len(suffix)]
        target = out / ('lower.' + step)
        files[cmd[i]] = str(target)
        if step == 'theorem':
            cmd[-1:-1] = ['--only', 'emitter-frame-']
        for i, arg in enumerate(cmd):
            if arg in files:
                cmd[i] = files[arg]
            elif opt.overlay and arg.startswith(root):
                alternate = opt.overlay / arg[len(root):]
                if alternate.is_file():
                    cmd[i] = str(alternate.resolve())
        (out / (step + '.json')).write_text(json.dumps(cmd, indent=2))
        print('running', step, flush=True)
        start = time.monotonic()
        subprocess.run(cmd, cwd=project, check=True)
        if not target.stat().st_size:
            raise ValueError(f'empty {target.name}')
        print('PASS', step, f'{time.monotonic()-start:.2f}s', target.stat().st_size,
              digest(target), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('query', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--compiler', type=Path, default=ROOT / 'build/effects')
    parser.add_argument('--threads', type=int, default=2)
    parser.add_argument('--overlay', type=Path)
    run(parser.parse_args())
