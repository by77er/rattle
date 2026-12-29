#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Freeze C0 inputs before a run, then repeat with --check after the run.

Run from a clean rattle/ checkout. Use --source NAME=FILE for generated clients.
The manifest identifies prebuilt inputs. It does not assert compiler provenance,
successful verification or that a workload executed the recorded flags.
"""
import argparse
import ast
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import subprocess
import sys

PINS_FILE = 'docs/effect-design/evidence/composable/measure.py'
LOGIC = 'compiler/cli/requests/tests/logic.args'
CORE = 'bazel-bin/library/core/core.'
FILES = [LOGIC, 'bazel-bin/bazel/logic.hashes', 'bazel-bin/bazel/linux_logic.hashes',
         *(CORE + ext for ext in ('rti', 'rtc', 'contracts', 'theorem'))]
CACHES = ['bazel-bin/bazel/checked_logic', 'bazel-bin/bazel/checked_linux_logic',
          CORE + 'contracts.cache', CORE + 'theorem.cache']


def git(directory, *args):
    return subprocess.check_output(['git', '-C', directory, *args], text=True).strip()


def digest(path):
    path = path.resolve(strict=True)
    if not path.is_file() or not path.stat().st_size:
        raise ValueError(f'expected nonempty file {path}')
    h = sha256()
    with path.open('rb') as src:
        for block in iter(lambda: src.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def cache(path):
    # Hash module names as well as content. Absolute Bazel output paths vary.
    modules = {p.relative_to(path).as_posix(): digest(p) for p in sorted(path.rglob('*.oantt'))}
    if not modules:
        raise ValueError(f'no checked modules in {path}')
    return dict(modules=len(modules), sha256=sha256(json.dumps(modules, sort_keys=True).encode()).hexdigest())


def libraries(root, revision, parent):
    # Read the study's pins from the exact measured commit, including sparse checkouts.
    tree = ast.parse(git(root, 'show', f'{revision}:{PINS_FILE}'))
    pins, = [ast.literal_eval(node.value) for node in tree.body
             if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'PINS'
                                                     for t in node.targets)]
    if set(pins) != {'rattle-service', 'rattle-async'}:
        raise ValueError('unexpected benchmark repositories')
    for name, pin in pins.items():
        if git(parent/name, 'rev-parse', '--verify', pin + '^{commit}') != pin:
            raise ValueError(f'unresolved library pin for {name}')
    return pins


def hardware():
    model = next((line.split(':', 1)[1].strip() for line in Path('/proc/cpuinfo').read_text().splitlines()
                  if line.startswith('model name')), platform.machine())
    cgroup = Path('/sys/fs/cgroup')
    return dict(architecture=platform.machine(), kernel=platform.release(), cpu=model,
                affinity=sorted(os.sched_getaffinity(0)),
                memory_bytes=os.sysconf('SC_PHYS_PAGES') * os.sysconf('SC_PAGE_SIZE'),
                limits={f: (cgroup/f).read_text().strip() for f in ('cpu.max', 'memory.max')
                        if (cgroup/f).is_file()})


def snapshot(root, parent, sources=(), workload_args=()):
    revision = git(root, 'rev-parse', 'HEAD')
    if git(root, 'status', '--porcelain', '--untracked-files=all'):
        raise ValueError('dirty source tree')
    tools = {'effects': os.environ.get('RATTLE', 'build/effects'),
             'requests': 'bazel-bin/compiler/cli/requests/requests',
             'antt': os.environ.get('ANTT', 'build/antt'),
             'antt-core': os.environ.get('ANTT_CORE', 'build/cargo/release/antt-core'),
             'python': sys.executable}
    inputs = {}
    for source in sources:
        key, eq, path = source.partition('=')
        if not key or not eq or key in inputs:
            raise ValueError('expected unique NAME=FILE sources')
        inputs[key] = digest(root/path)
    for name, path in tools.items():
        if not os.access(root/path, os.X_OK):
            raise ValueError(f'missing or non-executable {name} at {path}')
    result = dict(format='rattle-continuations-reference-1', revision=revision,
                  source_tree=git(root, 'rev-parse', revision + '^{tree}'),
                  manifest_script_sha256=digest(Path(__file__)), source_sha256=inputs,
                  prebuilt_inputs=True, tool_sha256={k: digest(root/v) for k, v in tools.items()},
                  artifact_sha256={f: digest(root/f) for f in FILES},
                  proof_caches={f: cache(root/f) for f in CACHES},
                  library_revisions=libraries(root, revision, parent), hardware=hardware(),
                  flags=dict(channel=['--core', '--native', '--suspend'],
                             ordinary=['--core', '--native'],
                             compiler=['--threads', '1', '--library-crates', 'core'],
                             logic=(root/LOGIC).read_text().splitlines(), workload=list(workload_args)))
    if git(root, 'rev-parse', 'HEAD') != revision or git(root, 'status', '--porcelain', '--untracked-files=all'):
        raise ValueError('source tree changed during snapshot')
    return result


def record(path, data, check):
    if check:
        original = json.loads(path.read_text())
        changed = sorted(k for k in data.keys() | original.keys()
                         if k not in original or k not in data or original[k] != data[k])
        if changed:
            raise ValueError('changed reference inputs: ' + ', '.join(changed))
    else:
        with path.open('x') as stream:
            json.dump(data, stream, indent=2, sort_keys=True)
            stream.write('\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path, help='fresh file outside the source checkout')
    parser.add_argument('--check', action='store_true', help='compare current inputs to an existing manifest')
    parser.add_argument('--libraries', type=Path, default=Path.cwd().parents[1], help='parent of pinned repositories')
    parser.add_argument('--source', action='append', default=[], metavar='NAME=FILE')
    parser.add_argument('--workload-arg', action='append', default=[], help='repeat for each benchmark argument')
    args = parser.parse_args()
    try:
        data = snapshot(Path.cwd(), args.libraries, args.source, args.workload_arg)
        record(args.manifest, data, args.check)
        print('Checked' if args.check else 'Recorded', 'C0 inputs at', data['revision'])
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, f'reference check failed: {error}\n')
