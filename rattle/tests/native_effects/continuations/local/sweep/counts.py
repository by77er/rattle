#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Collect one fully instrumented burst for each backend and fixture."""
import argparse
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import subprocess

from build import COUNTS, DEPTHS, EVENTS, HERE, MODES, ROOT, source


def expected(mode, depth, count, backend):
    refused = int(mode == 'refusal')
    replies = count - refused
    hops = depth - 1 if mode in ('forward', 'external') else 0
    trace = ('56756' if mode == 'external' else '')
    trace += ('0' + '3' * hops + '14') * replies + ('02' if refused else '')
    protocol = [0] * 8
    if backend == 'channel':
        # A refusal sees the final publication without a second Wait poll.
        # A forwarded publication also traverses one mailbox per outer layer.
        protocol = [
            2 * depth - 1 + (depth + 3 + hops) * count - depth * refused,
            (depth + 2 + hops) * count - depth * refused,
            2 * count - refused, replies + 1, (depth - 1) * (replies + 1),
            replies + 1, replies, depth,
        ]
    values = [trace.count(str(i)) for i in range(8)] + protocol
    return trace, dict(zip(EVENTS, values, strict=True))


def observe(executable, mode, depth, count):
    args = [executable, str(MODES.index(mode)), str(depth), str(count), '1']
    data = subprocess.check_output(args, text=True, timeout=20).splitlines()
    *counts, trace, phases = data
    if not trace.startswith('trace ') or any(not v.startswith('count ') for v in counts):
        raise ValueError('bad measurement or trace overflow')
    values = [int(v.split()[1]) for v in counts]
    return dict(counts=dict(zip(EVENTS, values, strict=True)), trace=trace[6:],
                allocator=json.loads(phases))


def validate(rows):
    if [(r['mode'], r['depth'], r['count']) for r in rows] != list(product(MODES, DEPTHS, COUNTS)):
        raise ValueError('wrong set of bursts')
    for row in rows:
        mode, depth, count = row['mode'], row['depth'], row['count']
        for backend in ('channel', 'local'):
            data = row[backend]
            trace, counters = expected(mode, depth, count, backend)
            key = f'{backend} {mode} {depth} {count}'
            if data['trace'] != trace:
                raise ValueError(f'wrong trace for {key}')
            if data['counts'] != counters:
                raise ValueError(f'wrong counts for {key}, expected {counters}, got {data["counts"]}')
            _, active, _, calibration = data['allocator']
            if calibration != [1, 1, 1, 2]:
                raise ValueError(f'allocator calibration failed for {key}')
            if mode == 'external':
                if active[0] <= 0 or active[0] != active[3]:
                    raise ValueError(f'unexpected thread allocations for {key}: {active}')
            elif active != [0, 0, 0, 0]:
                raise ValueError(f'unexpected allocation for {key}')
        if row['channel']['allocator'][1] != row['local']['allocator'][1]:
            raise ValueError(f'changed measured heap traffic for {key}')


def collect(directory, compiler):
    if (directory / 'input.rt').read_text() != source():
        raise ValueError('stale generated input')
    rows = []
    for mode, depth, count in product(MODES, DEPTHS, COUNTS):
        row = dict(mode=mode, depth=depth, count=count)
        for name in ('channel', 'local'):
            row[name] = observe(directory / (name + '.counts'), mode, depth, count)
        rows.append(row)
    validate(rows)

    def digest(path):
        return sha256(path.read_bytes()).hexdigest()

    scripts = ROOT / 'compiler/cli/scoped'
    inputs = [HERE / 'input.rt', HERE / 'driver.rt', HERE / 'meter.rt',
              scripts / 'suspend.py', scripts / 'local_transfer.py', ROOT / 'effects/resumable/src/lib.rt']
    artifacts = ['input.rt'] + [name + suffix for name in ('channel', 'local')
                                for suffix in ('', '.counts', '.rt', '.main.rt', '.counts.main.rt',
                                               '.counts.runtime/lib.rt')]
    return dict(compiler_sha256=digest(compiler),
                sources={str(p.relative_to(ROOT)): digest(p) for p in inputs},
                artifacts={p: digest(directory / p) for p in artifacts}, rows=rows)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--compiler', type=Path, default=ROOT / 'build/effects')
    args = parser.parse_args()
    report = collect(args.directory.resolve(), args.compiler)
    with args.output.open('x') as file:
        json.dump(report, file, indent=2)
        file.write('\n')
    print(f'{len(report["rows"])} matched bursts passed')
