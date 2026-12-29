#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Run unchanged library clients and matched diagnostic builds for C4."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(ROOT.parent / 'docs/effect-design/evidence/composable'))
sys.path.insert(0, str(ROOT / 'compiler/cli/scoped'))
import measure
import perf
import rewrites
from lower import Program


def inputs(repos, work):
    measure.snapshot(repos, work)
    rewrites.pinned_cases(repos, work)
    example = subprocess.check_output(['git', '-C', repos / 'rattle-async', 'archive',
                                       measure.PINS['rattle-async'], 'examples/context'])
    subprocess.run(['tar', '-xf', '-', '-C', work], input=example, check=True)
    source = (HERE.parents[1] / 'workload/main.rt').read_text()
    (work / 'workload.rt').write_text(Program(source, 'workload').emit())


def build(work, compiler, name, diagnostic=False):
    extra = ',events' if diagnostic else ''
    packages = {
        'async_core': ('core/src/lib.rt', ''),
        'rattle_async': ('runtime/src/lib.rt', ',async_core' + extra),
        'async_kit': ('kit/src/lib.rt', ',async_core' + extra),
        'rattle_service': ('service/src/lib.rt', extra),
        'toy': ('examples/toy/src/lib.rt', ',rattle_service'),
        'layers': ('tests/layers/src/main.rt', ',rattle_service,toy'),
        'context': ('tests/context/src/main.rt', ',rattle_async'),
        'example': ('examples/context/src/main.rt', ',rattle_async' + extra),
        'workload': ('workload.rt', ',rattle_service,async_core,rattle_async,async_kit' + extra),
    }
    deps = {'layers': ['rattle_service', 'toy'], 'example': ['async_core', 'rattle_async'],
            'context': ['async_core', 'rattle_async'],
            'workload': ['async_core', 'rattle_async', 'async_kit', 'rattle_service']}
    sources = [f'events={HERE / "events.rt"},core,std'] if diagnostic else []
    for package in [*deps[name], name]:
        file, requires = packages[package]
        sources.append(f'{package}={work / file},core,std{requires}')
    binary = work / (name + ('.meter' if diagnostic else '.clean'))
    subprocess.run([compiler, 'build', '--unproved', '--baseline', '--crate-name', name,
                    *measure.FLAGS, '--output', binary, *perf.STANDARD, *sources], cwd=ROOT, check=True)
    return binary


def edit(path, changes):
    text = path.read_text()
    for anchor, replacement in changes:
        if text.count(anchor) != 1:
            raise ValueError(f'stale diagnostic hook in {path.name} at {anchor}')
        text = text.replace(anchor, replacement)
    path.write_text(text)


def instrument(work):
    edit(work / 'runtime/src/task.rt', [
        ('turns::begin_poll();', 'events::event(1); turns::begin_poll();'),
        ('&mut work.future, &mut context) {', '&mut work.future, &mut context) { events::event(2);'),
        ('drop(work);\n                task.state', 'events::event(3); drop(work);\n                task.state'),
        ('Err(finished) => {', 'Err(finished) => { events::event(4);'),
        ('fn wake(self: Arc<Self>) {', 'fn wake(self: Arc<Self>) { events::event(5);'),
        ('fn wake_by_ref(self: &Arc<Self>) {', 'fn wake_by_ref(self: &Arc<Self>) { events::event(6);'),
    ])
    edit(work / 'runtime/src/join.rt', [
        ('put(&mut self.content, Content::Empty(waker));',
         'if waker.is_some() { events::event(19); } put(&mut self.content, Content::Empty(waker));')])
    edit(work / 'kit/src/semaphore.rt', [
        ('self.shared.give_back(kept.slip());', 'self.shared.give_back(kept.slip()); events::event(7);')])
    edit(work / 'service/src/slots.rt', [
        ('count.give_back(share, 1)', 'count.give_back(share, 1); events::event(8);')])
    example = work / 'examples/context/src/main.rt'
    edit(example, [
        ('fn main() {', 'fn run_admissions() -> u8 {'),
        ('Runtime::new(2)', 'Runtime::new(1)'),
        ('println!("could not start the runtime");\n        return;', 'return 1;'),
        ('let _ = runtime.run(respond(handle));',
         'if runtime.run(events::measure(0, respond(handle))).is_ok() { 0 } else { 2 }'),
        ('reply.await;', 'events::observe(1, &reply); reply.await;'),
        ('yield_now().await;', 'events::measure(2, yield_now()).await;'),
        ('current::<Request>()', 'events::event(9); current::<Request>()'),
        ('println!("request {}", request.id);', 'if request.id == 41 { events::event(10); } println!("request {}", request.id);'),
    ])
    workload = work / 'workload.rt'
    edit(workload, [
        ('fn main() -> u8 {', 'fn run_admissions() -> u8 {'),
        ('runtime.run(scope(7u8, serve()))',
         'runtime.run(events::measure(0, scope(7u8, events::measure(1, serve()))))'),
        ('retry(255, rattle_scope_1, rattle_scope_3, rattle_scope_2).await',
         'events::measure(2, retry(255, rattle_scope_1, rattle_scope_3, rattle_scope_2)).await'),
        ('select(pending, ready(())).await', 'select(events::measure(3, pending), ready(())).await'),
        ('execute(self.permits.clone(), self.started.clone(), job)',
         'events::measure(4, execute(self.permits.clone(), self.started.clone(), job))'),
        ('started.fetch_add(1, Ordering::SeqCst);', 'started.fetch_add(1, Ordering::SeqCst); events::event(11);'),
        ('yield_now().await;', 'events::measure(5, yield_now()).await; events::event(12);'),
        ('LayerError::Own(Busy))) => (),', 'LayerError::Own(Busy))) => events::event(13),'),
        ('LayerError::Own(Unauthorized)) => (),', 'LayerError::Own(Unauthorized)) => events::event(14),'),
        ('Either::Second(()) => (),', 'Either::Second(()) => events::event(15),'),
        ('tick as u64 + 5 => 0,', 'tick as u64 + 5 => { events::event(16); 0 },'),
        ('if slots.try_take().is_none() { return 7; }',
         'if slots.try_take().is_none() { return 7; } events::event(17);'),
        ('self.stack.call(job)', 'events::event(18); self.stack.call(job)'),
    ])
    meter = (measure.HERE / 'allocator.rt').read_text()
    for source in (example, workload):
        with source.open('a') as out:
            out.write('\n' + meter)
        edit(source, [('COUNTS[4 * PHASE.load(Relaxed) + kind]',
                       'let phase = PHASE.load(Relaxed); '
                       'let bucket = if phase == 1 && events::polling() { 2 } else { phase }; '
                       'COUNTS[4 * bucket + kind]'),
                      ('let status = run_admissions();',
                       'PHASE.store(1, Relaxed); let status = run_admissions();'),
                      ('#[unconfined]\nfn main() -> u8 {', '#[partial]\n#[unconfined]\nfn main() -> u8 {'),
                      ('let calibration = snapshot(12);', 'let calibration = snapshot(12); events::dump();')])


EVENTS = ['invalid', 'poll', 'pending', 'ready', 'cancel', 'wake', 'wake_by_ref',
          'permit_returned', 'slot_returned', 'context_read', 'request_41', 'worker_started',
          'worker_resumed', 'busy', 'unauthorized', 'lost_race', 'deadline_260', 'slot_reusable', 'submit',
          'register_join_waker']
FRAMES = {'example': ['respond', 'scoped_reply', 'yield_now'],
          'workload': ['scoped_serve', 'serve', 'retry', 'pending_reply', 'execute', 'yield_now']}
EXPECTED = {
    'example': 'poll register_join_waker pending poll wake_by_ref pending poll context_read wake ready poll request_41 ready',
    'workload': 'poll submit submit busy submit unauthorized worker_started wake_by_ref '
                'permit_returned slot_returned lost_race submit worker_started wake_by_ref pending '
                'poll worker_resumed permit_returned slot_returned deadline_260 slot_returned slot_reusable ready',
}
KINDS = ['allocate', 'allocate_zeroed', 'reallocate', 'deallocate']


def digest(file):
    with file.open('rb') as fp:
        h = hashlib.sha256()
        for chunk in iter(lambda: fp.read(1024 * 1024), b''):
            h.update(chunk)
        return h.hexdigest()


def run(binary):
    result = subprocess.run([binary], check=True, capture_output=True, text=True, timeout=120)
    if result.stderr:
        raise ValueError(f'{binary.name} unexpected stderr {result.stderr}')
    return result.stdout.splitlines()


def smoke(name, lines):
    if name == 'layers':
        if len(lines) != 64 or not all(line.startswith('ok:') for line in lines):
            raise ValueError(f'failed layers suite {lines}')
    elif lines != {'example': ['request 41'], 'workload': [],
                   'context': [f'ok: job contexts with {n} worker(s)' for n in (1, 4)]}[name]:
        raise ValueError(f'{name} unexpected output {lines}')
    return lines


def parse(name, output):
    if name == 'example':
        smoke(name, output[:1])
        output = output[1:]
    frames, trace = {}, []
    for line in output[:-1]:
        kind, *fields = line.split()
        if kind == 'event':
            [key] = map(int, fields)
            trace.append(EVENTS[key])
        elif kind == 'frame':
            slot, size, align = map(int, fields)
            field = FRAMES[name][slot]
            if field in frames or size <= 0 or align <= 0 or size % align:
                raise ValueError('invalid frame measurement ' + line)
            frames[field] = {'bytes': size, 'alignment': align}
        else:
            raise ValueError('unknown measurement ' + line)
    if list(frames) != FRAMES[name] or trace != EXPECTED[name].split():
        raise ValueError(f'{name} unexpected frames or event sequence {frames} {trace}')
    before, outside, polls, calibration = json.loads(output[-1])
    if before != [0] * 4 or calibration != [1, 1, 1, 2]:
        raise ValueError(f'allocator calibration failed {output[-1]}')
    totals = [a+b for a, b in zip(outside, polls, strict=True)]
    if (len(totals) != len(KINDS) or any(x < 0 for x in outside + polls)
            or totals[0] + totals[1] != totals[3] or not polls[0]):
        raise ValueError(f'allocator measurements inconsistent {output[-1]}')
    return frames, trace, tuple(totals + polls)


def report(binary, name, count):
    import statistics
    samples = Counter()
    original = None
    for _ in range(count):
        frames, trace, values = parse(name, run(binary))
        if original is None:
            original = frames, trace
        if original != (frames, trace):
            raise ValueError(f'{name} unstable frames or trace')
        samples[values] += 1
    calls = list(samples.elements())
    medians = {phase: statistics.median(sum(row[i:i+3]) for row in calls)
               for phase, i in [('total', 0), ('poll', 4)]}
    histogram = [{'runs': n, 'total': dict(zip(KINDS, row[:4], strict=True)),
                  'poll': dict(zip(KINDS, row[4:], strict=True))} for row, n in sorted(samples.items())]
    return dict(frames=frames, trace=trace, counts=dict(Counter(trace)),
                calls=histogram, allocation_medians=medians)


def compare(before, after):
    for key in ('schema', 'pins', 'runs', 'inputs', 'roots'):
        if before[key] != after[key]:
            raise ValueError('different benchmark inputs in ' + key)
    for name, control in after['unchanged'].items():
        if before['unchanged'][name]['stdout'] != control['stdout']:
            raise ValueError('changed upstream output from ' + name)
    for name in FRAMES:
        old, new = [data['diagnostic'][name] for data in (before, after)]
        for key in ('frames', 'trace', 'counts'):
            if old[key] != new[key]:
                raise ValueError(f'{name} changed {key}')
        for phase in ('poll', 'total'):
            if new['allocation_medians'][phase] > old['allocation_medians'][phase]:
                raise ValueError(f'{name} increased median {phase} allocations')
        for field in KINDS[:3]:
            if max(x['poll'][field] for x in new['calls']) > max(x['poll'][field] for x in old['calls']):
                raise ValueError(f'{name} increased maximum in-poll {field} calls')
    print('PASS unchanged client output, frame sizes, ordered traces and allocation checks')


def artifact(binary):
    return dict(elf_bytes=binary.stat().st_size, sha256=digest(binary))


def root_sizes(work, compiler):
    # Measure the futures of unchanged applications, without wrapping their
    # expressions. Only Runtime.run prints the static layout of its input.
    path = work / 'runtime/src/runtime.rt'
    original = path.read_text()
    edit(path, [('self.handle.spawn(future).wait()',
                 'std::println!("layout {} {}", std::mem::size_of::<F>(), std::mem::align_of::<F>()); '
                 'self.handle.spawn(future).wait()')])
    labels = ['nested', 'outliving_parent', 'scoped_cancellation', 'interleaved', 'read_twice']
    roots = {}
    for name, fields in [('context', labels * 2), ('example', ['respond']), ('workload', ['scoped_serve'])]:
        lines = run(build(work, compiler, name))
        smoke(name, [s for s in lines if not s.startswith('layout ')])
        values = [line.split()[1:] for line in lines if line.startswith('layout ')]
        result = []
        for field, (size, align) in zip(fields, values, strict=True):
            if int(size) <= 0 or int(align) <= 0 or int(size) % int(align):
                raise ValueError(f'invalid {name} layout {size} {align}')
            result.append(dict(future=field, bytes=int(size), alignment=int(align)))
        if name == 'context':
            if result[:len(labels)] != result[len(labels):]:
                raise ValueError('context layouts differ by worker count')
            result = result[:len(labels)]
        roots[name] = result
        print(f'PASS {name} root sizes {result}', flush=True)
    path.write_text(original)
    return roots


def bench(repos, compiler, work, count, cpu):
    inputs(repos, work)
    data = dict(schema=1, pins=measure.PINS, runs=count, cpu=cpu, compiler=digest(compiler),
                inputs={'workload': digest(work / 'workload.rt'), 'events': digest(HERE / 'events.rt'),
                        'meter': digest(measure.HERE / 'allocator.rt')},
                unchanged={}, diagnostic={})
    for name in ['context', 'example', 'layers', 'workload']:
        binary = build(work, compiler, name)
        lines = smoke(name, run(binary))
        data['unchanged'][name] = dict(**artifact(binary), stdout=lines)
        print(f'PASS {name} unchanged, {len(lines)} output lines', flush=True)
    data['roots'] = root_sizes(work, compiler)
    instrument(work)
    for path in ['runtime/src/task.rt', 'runtime/src/join.rt', 'service/src/slots.rt', 'kit/src/semaphore.rt',
                 'examples/context/src/main.rt', 'workload.rt']:
        data['inputs'][path] = digest(work / path)
    for name in FRAMES:
        binary = build(work, compiler, name, diagnostic=True)
        affinity = os.sched_getaffinity(0)
        try:
            os.sched_setaffinity(0, {cpu})
            result = report(binary, name, count)
        finally:
            os.sched_setaffinity(0, affinity)
        [top] = data['roots'][name]
        if result['frames'][top['future']] != {k: top[k] for k in ('bytes', 'alignment')}:
            raise ValueError('diagnostic build changed root layout for ' + name)
        data['diagnostic'][name] = dict(**artifact(binary), **result)
        print(f'PASS {name} {count} runs, counts {result["counts"]}, '
              f'allocation medians {result["allocation_medians"]}', flush=True)
    return data


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('repos', type=Path, help='directory containing both pinned clones')
    parser.add_argument('--compiler', type=Path, default=os.environ.get('RATTLE', ROOT / 'build/effects'))
    parser.add_argument('--record', type=Path, required=True)
    parser.add_argument('--baseline', type=Path)
    parser.add_argument('--runs', type=int, default=31, help='diagnostic repetitions, odd and at least 3')
    parser.add_argument('--cpu', type=int, default=min(os.sched_getaffinity(0)))
    args = parser.parse_args()
    if args.runs < 3 or args.runs % 2 == 0 or args.cpu not in os.sched_getaffinity(0):
        parser.error('select an odd run count of at least 3 and an available CPU')
    with tempfile.TemporaryDirectory() as tmp:
        result = bench(args.repos.resolve(), args.compiler.resolve(), Path(tmp), args.runs, args.cpu)
    with args.record.open('x') as file:
        json.dump(result, file, sort_keys=True, indent=2)
        file.write('\n')
    if args.baseline:
        compare(json.loads(args.baseline.read_text()), result)
