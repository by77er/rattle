#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Build and compare five successive settlement clients. Run from rattle/."""
import argparse
import difflib
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
STAGES = ['baseline', 'second provider', 'retry', 'cancel', 'refund']
FILES = {
    'ordinary': [('single', 'main_gateway'), ('single', 'main_second'), ('retry', 'main_choice'),
                 ('cancel', 'main_cancel'), ('cancel', 'main_cancel')],
    'effects': [('once', 'one'), ('once', 'two'), ('retry', 'three'),
                ('cancel', 'interrupt'), ('cancel', 'interrupt')],
}
# second provider, approved, failed attempts before success, interrupt on attempt
CASES = [(False, False, 0, 0), (False, True, 0, 0), (True, True, 0, 0),
         (False, True, 1, 0), (True, True, 2, 0), (True, True, 3, 0),
         (False, True, 0, 1), (True, True, 1, 2), (False, True, 2, 3)]
REPEATS = 8192


def source(kind, stage):
    if kind == 'async_control' and stage < 4:
        return source('ordinary', stage)
    provider = 'ordinary' if kind == 'async_control' else kind
    paths = ['domain/base', provider + '/gateway']
    if stage >= 2:
        paths.append(provider + '/secondary')
    if kind == 'async_control':
        paths.extend(['async_control/checkout', 'async_control/run'])
    else:
        paths.extend(kind + '/' + part for part in FILES[kind][stage-1])
    if stage == 5:
        paths.append('domain/refunds')
    return '\n'.join((HERE / (p + '.rt')).read_text() for p in paths)


def oracle(stage, second, allowed, failures, cancel):
    if not allowed:
        return 0, 0, False
    limit = 3 if stage >= 3 else 1
    success = max(failures + 1, 2 if second and stage >= 2 else 1)
    if stage >= 4 and 0 < cancel <= min(limit, success):
        return cancel, 0, True
    return min(limit, success), 42 if success <= limit else 0, False


def driver(stage, opaque=False, repeats=REPEATS):
    extra = ', first: u8, next: u8, returned: u8' if stage == 5 else ''
    end = 'refunds(book, first, next) == returned' if stage == 5 else 'true'
    text = (HERE / "consumer.rt").read_text() + f"""
fn probe(second: bool, allowed: bool, failures: u8, cancel_at: u8,
         attempts: u8, paid: u8, review: bool{extra}) -> bool {{
    let book = reconcile(second, 42, allowed, failures, cancel_at);
    if book.held != 0 || book.approved != allowed || book.attempts != attempts
        || book.review != review || book.paid != paid {{ return false; }}
    {end}
}}

fn main() -> u8 {{
    let mut remaining = {repeats}u32;
    while remaining != 0 {{
"""
    for index, case in enumerate(CASES):
        expected = oracle(stage, *case)
        values = case + expected
        if stage == 5:
            first, second = [(14, 32), (50, 20), (14, 28)][index % 3]
            paid = expected[1]
            total = first if first <= paid else 0
            if second <= paid - total:
                total += second
            values += (first, second, total)
        args = ', '.join(str(x).lower() for x in values)
        text += f'        if !probe({args}) {{ return {index+1}; }}\n'
    if opaque:
        # Keep fixed fixtures but prevent constant propagation into settlement.
        args = 'second, 42, allowed, failures, cancel_at'
        hidden = ', '.join(f'core::hint::black_box({x})' for x in args.split(', '))
        if text.count('reconcile(' + args + ')') != 1:
            raise ValueError('missing settlement call')
        text = text.replace('reconcile(' + args + ')', 'reconcile(' + hidden + ')')
    return text + '        remaining -= 1;\n    }\n    0\n}\n'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def code_lines(src):
    return [s.strip() for s in src.splitlines() if s.strip() and not s.strip().startswith('//')]


def changes(before, after):
    lhs, rhs = code_lines(before), code_lines(after)
    opcodes = difflib.SequenceMatcher(None, lhs, rhs, autojunk=False).get_opcodes()
    removed, added = [], []
    for tag, a, b, c, d in opcodes:
        if tag != 'equal':
            removed.extend(lhs[a:b])
            added.extend(rhs[c:d])

    def clauses(lines):
        return sum(s.startswith(('requires ', 'ensures ', 'canceled ', 'effects ', 'ghost '))
                   for s in lines)
    return dict(lines=len(rhs), removed=len(removed), added=len(added),
                contracts=clauses(rhs), removed_contracts=clauses(removed),
                added_contracts=clauses(added))


def answers(folder):
    # A large proof can be split across several cache pieces.
    result = []
    for path in folder.glob('Rattle-app-crate-answers*.oantt'):
        prefix = b'--@ interface '
        interface, = [json.loads(line[len(prefix):]) for line in path.read_bytes().splitlines()
                      if line.startswith(prefix)]
        result.extend(e['spelling'] for e in interface['exports'])
    if not any(s.startswith('reconcile-') for s in result):
        raise ValueError('no downstream proof answers found')
    return sorted(result)


def build(work, kind, stage, destination, opaque, repeats=REPEATS):
    src = work / 'app.rt'
    src.write_text(source(kind, stage) + driver(stage, opaque, repeats))
    out = work / 'out'
    cmd = [sys.executable, '-B', 'compiler/cli/scoped/check.py', '--core', '--native']
    if kind == 'effects' and stage >= 4:
        cmd.append('--suspend')
    start = time.perf_counter()
    milestones = {}
    with subprocess.Popen(cmd + ['-o', str(out), f'app={src}'], stdout=subprocess.PIPE,
                          env=dict(os.environ, RATTLE=str(Path('build/effects').absolute())),
                          text=True) as child:
        for line in child.stdout:
            milestones[line.strip()] = round(time.perf_counter() - start, 4)
    if child.returncode or 'native verdict passed' not in milestones:
        raise RuntimeError(f'failed {kind} {stage}: {milestones}')
    exe = out/'checked/app'
    destination.write_bytes(exe.read_bytes())
    destination.chmod(0o700)
    subprocess.run([destination], check=True, timeout=30)
    return dict(source_sha256=digest(src), binary_sha256=digest(exe),
                bytes=exe.stat().st_size, milestones=milestones,
                answers=answers(out/'app/app.theorem.cache'))


def timed(exe):
    start = time.perf_counter_ns()
    subprocess.run([exe], check=True)
    return time.perf_counter_ns() - start


def measure(path, rounds, samples, opaque, repeats=REPEATS):
    if not Path('compiler/cli/scoped/check.py').is_file():
        raise ValueError('run from rattle/')
    if path.exists() or rounds < 1 or samples < 1 or not 0 < repeats < 2**32:
        raise ValueError('choose a fresh report path and positive sample counts')
    revision = subprocess.check_output(['git','rev-parse','HEAD'], text=True).strip()
    if subprocess.check_output(['git','status','--porcelain']):
        raise ValueError('require a clean checkout')
    tools = ['build/effects', 'build/antt', 'bazel-bin/compiler/cli/requests/requests']
    report = dict(revision=revision, tools={tool:digest(Path(tool)) for tool in tools},
                  repeats=repeats, cases=CASES, opaque=opaque, rounds=rounds, samples=samples, stages=[])
    order = list(FILES)
    cpu = min(os.sched_getaffinity(0))
    report['cpu'] = cpu
    report['model'] = next(s.split(':',1)[1].strip() for s in Path('/proc/cpuinfo').read_text().splitlines()
                           if s.startswith('model name'))
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for stage, label in enumerate(STAGES, 1):
            if opaque and stage == 4:
                order.append('async_control')
            current = dict(stage=stage, change=label)
            report['stages'].append(current)
            for kind in order:
                before = source(kind,stage-1) if stage > 1 else ''
                current[kind] = dict(delta=changes(before,source(kind,stage)), times=[], runtime_ns=[])
            for iteration in range(rounds):
                for kind in order:
                    print(stage, label, iteration+1, kind, flush=True)
                    row = current[kind]
                    with tempfile.TemporaryDirectory(dir=root) as work:
                        result = build(Path(work), kind, stage, root/kind, opaque, repeats)
                    row['times'].append(result.pop('milestones'))
                    for key, value in result.items():
                        if row.setdefault(key,value) != value:
                            raise ValueError(f'{kind} {stage} changed {key} across runs')
                    path.write_text(json.dumps(report, indent=2)+'\n')
                order.reverse()
            affinity = os.sched_getaffinity(0)
            try:
                os.sched_setaffinity(0, {cpu})
                for kind in order:
                    timed(root/kind)
                for _ in range(samples):
                    for kind in order:
                        current[kind]['runtime_ns'].append(timed(root/kind))
                    order.reverse()
            finally:
                os.sched_setaffinity(0, affinity)
            for kind in order:
                row = current[kind]
                row['median_ns_per_case'] = round(statistics.median(row['runtime_ns'])/(len(CASES)*repeats),2)
                row['median_verdict_seconds'] = statistics.median(t['native verdict passed'] for t in row['times'])
            path.write_text(json.dumps(report, indent=2)+'\n')
    if revision != subprocess.check_output(['git','rev-parse','HEAD'], text=True).strip() or subprocess.check_output(['git','status','--porcelain']):
        raise ValueError('checkout changed during study')
    report['complete'] = True
    path.write_text(json.dumps(report, indent=2)+'\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output',type=Path)
    parser.add_argument('--rounds',type=int,default=3)
    parser.add_argument('--samples',type=int,default=20)
    parser.add_argument('--repeats',type=int,default=REPEATS,
                        help='number of times to execute all nine cases per process')
    parser.add_argument('--opaque',action='store_true',
                        help='hide runtime inputs from the optimizer and include manual futures')
    args = parser.parse_args()
    measure(args.output.absolute(), args.rounds, args.samples, args.opaque, args.repeats)
