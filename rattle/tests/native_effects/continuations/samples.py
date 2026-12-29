#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
r"""Time two Linux executables on one CPU. Each invocation must run the same batch.

Example from rattle/:
    python3 -B tests/native_effects/continuations/samples.py ./old ./new /tmp/result.json \
        --workload reply-1000-depth-4 --gate dispatch --cases 9437184

Use instrumented builds separately to compare traces and protocol event counts.
A timing pass alone cannot certify a backend. The confidence interval assumes
independent paired ratios drawn from the same distribution. Inspect per-run
medians and the raw order for drift before interpreting the pooled result.
"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
from statistics import median
import subprocess
from time import perf_counter_ns


LIMITS = {'dispatch': 0.90, 'regression': 1.05}  # candidate time / reference time
MIN_NS = 50_000_000  # use larger batches for short workloads, never discard outliers


def interval(ratios):
    """Distribution-free two-sided median interval with at least 95% coverage."""
    ordered = sorted(ratios)
    n = len(ordered)
    # Exclude k observations at each end. The probability of fewer than
    # k+1 successes in n fair coin flips must not exceed 1/40 on either tail.
    if n < 6:
        raise ValueError('too few paired samples for a finite 95% interval')
    tail = 0
    for k in range(n):
        tail += math.comb(n, k)
        if 40 * tail > 2**n:
            break
    return ordered[k-1], ordered[n-k]


def summarize(runs, gate, cases):
    if len(runs) < 2 or sum(map(len, runs)) < 30 or cases < 1:
        raise ValueError('need multiple runs, at least 30 pairs and a positive case count')
    by_run = []
    times = {'reference': [], 'candidate': []}
    for run in runs:
        if not run:
            raise ValueError('empty run')
        ratios = []
        for pair in run:
            for role in times:
                elapsed = pair[role + '_ns']
                if elapsed <= 0:
                    raise ValueError('nonpositive duration')
                times[role].append(elapsed)
            ratios.append(pair['candidate_ns'] / pair['reference_ns'])
        by_run.append(ratios)
    ratios = [ratio for run in by_run for ratio in run]
    low, high = interval(ratios)
    limit = LIMITS[gate]
    short = sum(t < MIN_NS for values in times.values() for t in values)
    decision = 'inconclusive'
    if not short:
        if high <= limit:
            decision = 'pass'
        elif low > limit:
            decision = 'fail'
    return dict(pairs=len(ratios), median_ratio=median(ratios), ci95=[low, high],
                run_medians=[median(run) for run in by_run],
                median_ns_per_case={k: median(v) / cases for k, v in times.items()},
                limit=limit, minimum_ns=MIN_NS, short_samples=short, decision=decision)


def executable_hash(path):
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def measure(reference, candidate, *, workload, gate, runs=3, pairs=10, cases=1, cpu=None, args=()):
    if runs < 2 or pairs < 1 or runs * pairs < 30 or cases < 1:
        raise ValueError('need multiple runs, at least 30 pairs and a positive case count')
    commands = {'reference': reference.resolve(strict=True), 'candidate': candidate.resolve(strict=True)}
    binaries = {role: executable_hash(path) for role, path in commands.items()}
    affinity = os.sched_getaffinity(0)
    cpu = min(affinity) if cpu is None else cpu
    if cpu not in affinity:
        raise ValueError('CPU unavailable to this process')
    streams = None
    samples = []
    try:
        os.sched_setaffinity(0, {cpu})
        for run in range(runs):
            group = []
            samples.append(group)
            # Warm up both executables at the start of every run. Reverse
            # which one goes first both between pairs and between runs.
            for index in range(-1, pairs):
                order = list(commands)
                if (run + index) % 2:
                    order.reverse()
                pair = {'first': order[0]}
                for role in order:
                    start = perf_counter_ns()
                    proc = subprocess.run([commands[role], *args], check=True, capture_output=True)
                    pair[role + '_ns'] = perf_counter_ns() - start
                    observed = (proc.stdout, proc.stderr)
                    if streams is None:
                        streams = observed
                    if streams != observed:
                        raise ValueError(f'output changed in run {run+1}, pair {index+1}, {role}')
                if index >= 0:
                    group.append(pair)
    finally:
        os.sched_setaffinity(0, affinity)
    if binaries != {role: executable_hash(path) for role, path in commands.items()}:
        raise ValueError('executable changed during sampling')
    return dict(workload=workload, gate=gate, cpu=cpu, cases_per_process=cases,
                args=list(args), warmup_pairs_per_run=1, executable_sha256=binaries,
                stdout_sha256=hashlib.sha256(streams[0]).hexdigest(),
                stderr_sha256=hashlib.sha256(streams[1]).hexdigest(),
                runs=samples, summary=summarize(samples, gate, cases))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('reference', type=Path)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--workload', required=True)
    parser.add_argument('--gate', choices=LIMITS, required=True)
    parser.add_argument('--runs', type=int, default=3)
    parser.add_argument('--pairs', type=int, default=10, help='timed pairs per run')
    parser.add_argument('--cpu', type=int)
    parser.add_argument('--cases', type=int, default=1, help='cases in one invocation')
    parser.add_argument('--arg', action='append', dest='args', default=[], help='shared argument, repeatable')
    options = vars(parser.parse_args())
    path = options.pop('output')
    if path.exists():
        parser.error('choose a fresh output path')
    try:
        report = measure(**options)
        with path.open('x') as handle:
            json.dump(report, handle, indent=2)
            handle.write('\n')
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.error(str(error))
    print(json.dumps(report['summary']))


if __name__ == '__main__':
    main()
