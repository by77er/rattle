#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Verify private policy migrations in clean checkouts of both library repositories."""
from pathlib import Path
import subprocess as sp
import sys

import measure as m

CHANGES = {
    'service': ('slots.rt', [
        ('if self.in_use < self.limit {', 'if admits(self.in_use, self.limit) {'),
    ]),
    'core': ('budget.rt', [
        ('if self.left == 0 { (Budget::full(), false) } else { (Budget { left: self.left - 1 }, true) }',
         'begin(self)'),
    ]),
    'runtime': ('turns.rt', [
        ('''match ask() {
        Ok(()) => Poll::Ready(()),
        Err(refused) => {
            refused.wake(context.waker());
            Poll::Pending
        }
    }''', 'handle { schedule(context) } with { PollQuota => Local }'),
    ]),
    'kit': ('wakes.rt', [
        ('''if let Some(Owed(waker)) = waiter {
        waker.wake();
    }''', 'handle { release(waiter) } with { Wake => Direct }'),
        ('''let Givers(mut givers) = givers;
    while let Some(waker) = givers.take_up_to(u128::MAX) {
        waker.wake();
    }''', 'handle { release_all(givers) } with { Wake => Direct }'),
    ]),
}


def rewrite(root, package):
    file, changes = CHANGES[package]
    target = root / package / 'src' / file
    body = target.read_text()
    for before, after in changes:
        if body.count(before) != 1:
            raise ValueError(f'expected one occurrence in {file}: {before}')
        body = body.replace(before, after)
    edited = root / file
    edited.write_text(body + '\n' + (m.HERE / 'rewrites' / f'{package}.rt').read_text())
    sp.run([sys.executable, '-B', 'compiler/cli/scoped/lower.py', '--crate', m.CRATES[package],
            edited, '-o', target], check=True, cwd=m.RATTLE)


def pinned_cases(repos, root):
    for repo, paths in (('rattle-service', ['examples/toy', 'tests/layers']),
                        ('rattle-async', ['tests/context'])):
        archive = sp.check_output(['git', '-C', repos / repo, 'archive', m.PINS[repo], *paths])
        sp.run(['tar', '-xf', '-', '-C', root], input=archive, check=True)


def upstream(root, case):
    """The pinned upstream BUILD files set proved = False for these test drivers."""
    import perf
    libraries = {
        'layers': [f'rattle_service={root}/service/src/lib.rt,core,std',
                   f'toy={root}/examples/toy/src/lib.rt,core,std,rattle_service',
                   f'layers={root}/tests/layers/src/main.rt,core,std,rattle_service,toy'],
        'context': [f'async_core={root}/core/src/lib.rt,core,std',
                    f'rattle_async={root}/runtime/src/lib.rt,core,std,async_core',
                    f'context={root}/tests/context/src/main.rt,core,std,rattle_async'],
    }
    executable = root / case
    sp.run([m.COMPILER, 'build', '--unproved', '--baseline', '--crate-name', case, *m.FLAGS,
            '--output', executable, *perf.STANDARD, *libraries[case]], check=True, cwd=m.RATTLE)
    result = sp.run([executable], capture_output=True, check=True, timeout=120, text=True)
    observations = result.stdout.splitlines()
    if not observations or any(not line.startswith('ok:') for line in observations):
        raise RuntimeError(f'unexpected {case} output: {result.stdout}')
    return {'elf_bytes': executable.stat().st_size, 'ok_lines': len(observations)}


def caller(root, case):
    crate = 'consumer'
    src = m.HERE / 'clients' / f'{case}.rt'
    packages = ['service'] if case == 'service' else ['core', 'runtime', 'kit']
    deps = m.STD + [root / m.CRATES[p] for p in packages]
    view = m.interfaces(deps)
    proofs = [*m.LOGIC, *m.contracts(deps)]
    theorem = root / f'{case}.theorem'
    elapsed = {}
    elapsed['theorem'] = m.invoke('theorem', crate, theorem, *view, *proofs,
                                  '--antt', 'Lib.antt=tests/native_effects/frames/proofs/Lib.antt',
                                  '--untracked', src)
    elapsed['typing'] = m.invoke('typing', crate, root / f'{case}.typing', *proofs, theorem)
    move = 'drop(slot);' if case == 'service' else 'drop(held);'
    changed = root / 'reuse.rt'
    if src.read_text().count(move) != 1:
        raise ValueError('move mutation no longer applies')
    changed.write_text(src.read_text().replace(move, move + ' ' + move))
    negative = sp.run([m.COMPILER, 'mir', '--crate-name', crate, *m.FLAGS, *view,
                       '--output', root / 'reuse.mir', changed], cwd=m.RATTLE,
                      stderr=sp.PIPE, text=True)
    if not negative.returncode or 'may have been moved' not in negative.stderr:
        raise RuntimeError(f'unexpected reuse result: {negative.stderr}')
    return {'seconds': elapsed, 'rejected_reuse': True}


def executable(root, case):
    import hashlib
    import time
    packages = ['service'] if case == 'service' else ['core', 'runtime', 'kit']
    bases = m.STD + [root / m.CRATES[p] for p in packages]
    linux = [*m.LOGIC[:-2], '--logic', 'RattleLinuxHost=logic/linux/host/src',
             '--checked-logic', 'bazel-bin/bazel/checked_linux_logic']
    linux[1] = 'bazel-bin/bazel/linux_logic.hashes'
    output = root / f'{case}.out'
    begin = time.monotonic()
    sp.run([m.COMPILER, 'verdict', '--threads', '1', '--crate-name', 'consumer',
            '--output', output, *linux, *(base.with_suffix('.theorem') for base in bases),
            root / f'{case}.theorem'], check=True, cwd=m.RATTLE)
    if output.with_suffix('.out.axioms').exists() or output.with_suffix('.axioms').exists():
        raise RuntimeError('unexpected additional axioms')
    verdict = round(time.monotonic() - begin, 3)
    sp.run([output], check=True, timeout=30)
    return {'verdict_seconds': verdict, 'elf_bytes': output.stat().st_size,
            'elf_sha256': hashlib.sha256(output.read_bytes()).hexdigest(), 'exit': 0}


def modified_modules(root):
    metrics = {}
    for package, (name, _) in CHANGES.items():
        authored = (root / name).read_text()
        compiled = (root / package / 'src' / name).read_text()
        metrics[package] = {
            'source': name,
            'authored_lines': len(authored.splitlines()),
            'request_sites': authored.count('perform '),
            'installation_sites': authored.count('handle {'),
            'generated_handler_parameters': compiled.count('rattle_scope_arg0:'),
        }
    return metrics


def compare_interfaces(before, after):
    import hashlib
    result = {}
    for package, crate in m.CRATES.items():
        result[package] = {}
        for ext in ('rti', 'rtc'):
            path = f'{crate}.{ext}'
            original = (before / path).read_bytes()
            changed = (after / path).read_bytes()
            if original != changed:
                raise ValueError(f'changed interface: {path}')
            result[package][ext] = hashlib.sha256(changed).hexdigest()
    return result


def ownership(root):
    cases = {
        'runtime': ('refused.wake(context.waker());', '', "can't be dropped"),
        'kit': ('waker.wake();', 'waker.wake(); waker.wake();', 'may have been moved'),
    }
    rejected = []
    for package, (before, after, expected) in cases.items():
        module = root / package / 'src' / CHANGES[package][0]
        saved = module.read_text()
        if saved.count(before) != 1:
            raise ValueError('ownership mutation no longer applies')
        try:
            module.write_text(saved.replace(before, after))
            run = sp.run([m.COMPILER, 'mir', '--crate-name', m.CRATES[package], *m.FLAGS,
                          *m.interfaces([*m.STD, root / 'async_core']), '--output', root / 'bad.mir',
                          module.parent / 'lib.rt'], cwd=m.RATTLE, stderr=sp.PIPE, text=True)
            if not run.returncode or expected not in run.stderr:
                raise RuntimeError(f'unexpected {package} ownership result: {run.stderr}')
            rejected.append(package)
        finally:
            module.write_text(saved)
    return rejected


def main():
    import argparse
    import hashlib
    import json
    import tempfile
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('repos', type=Path, help='parent of rattle-service and rattle-async')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = {'complete': False, 'library_revisions': m.PINS,
              'compiler_sha256': hashlib.sha256(m.COMPILER.read_bytes()).hexdigest()}

    def save():
        args.output.write_text(json.dumps(result, indent=2) + '\n')

    save()
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        for variant in ('original', 'rewritten'):
            report = {'library': {}, 'clients': {}, 'upstream_smoke': {}}
            result[variant] = report
            root = home / variant
            root.mkdir()
            m.snapshot(args.repos, root)
            pinned_cases(args.repos, root)
            for package in m.CRATES:
                print('Checking', variant, package, flush=True)
                if variant == 'rewritten':
                    rewrite(root, package)
                report['library'][package] = {'seconds': m.verify(root, package),
                                               'counts': m.metrics(root / package)}
                save()
            for case in ('service', 'async'):
                print('Checking caller', variant, case, flush=True)
                data = caller(root, case)
                if variant == 'rewritten':
                    data['native'] = executable(root, case)
                report['clients'][case] = data
                save()
            for case in ('layers', 'context'):
                print('Running upstream smoke test', variant, case, flush=True)
                data = upstream(root, case)
                if data['ok_lines'] != {'layers': 64, 'context': 2}[case]:
                    raise RuntimeError('missing upstream cases')
                report['upstream_smoke'][case] = data
                save()
        result['modified_modules'] = modified_modules(home / 'rewritten')
        result['identical_interfaces'] = compare_interfaces(home / 'original', home / 'rewritten')
        result['rejected_ownership'] = ownership(home / 'rewritten')
        result['complete'] = True
        save()


if __name__ == '__main__':
    main()
