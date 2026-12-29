#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Run the two-crate handler fixture and check the provider's actual MIR.

The source-side input is the ordinary async function produced by scoped
lowering. This check does not certify the translation of perform to await.
"""
import argparse
from pathlib import Path
import subprocess
import sys
import tempfile

from placement import HERE, extract, modules, verdict, kernels


def check(work, bundle, recheck=False):
    source = bundle/'input/src/input.rt'
    quote = extract(source, crate='input', dependencies=[bundle/'resumable/resumable'])
    src = modules(work, quote, proof='Parse.antt')
    crates = [bundle/name/name for name in ('resumable', 'input', 'app')]
    proofs = [base.with_suffix('.theorem') for base in crates]
    result = verdict(work, src, 'checked', proofs)
    if result.returncode or not (work/'checked.cache/TreeBudget.Placement.oantt').is_file():
        raise ValueError('missing provider placement verdict\n' + result.stdout)
    if (work/'checked').read_bytes() != (bundle/'checked/app').read_bytes():
        raise ValueError('provider proof changed the executable')
    subprocess.run([work/'checked'], check=True, timeout=10)
    print('PASS linked input::parse lowering, unchanged executable and handled result', flush=True)
    if recheck:
        caches = [base.with_suffix(ext) for base in crates[:-1]
                  for ext in ('.contracts.cache', '.theorem.cache')]
        caches.append(crates[-1].with_suffix('.theorem.cache'))
        kernels(work, goals=('same_verdict', 'placement', 'lowered_parse', 'linked_parse'),
                caches=caches)

    # A different witness can point to a different method even though the
    # child, destination, continuation label and saved fields still agree.
    path = src/'Source.antt'
    before = path.read_text()
    await_site = 'S.await 3 6 7 7 1 '
    if before.count(await_site) != 1:
        raise ValueError('stale witness mutation')
    path.write_text(before.replace(await_site, 'S.await 3 6 7 0 1 '))
    bad = verdict(work, src, 'changed', proofs)
    if not bad.returncode or 'lower_coroutine' not in bad.stdout or 'some parse' not in bad.stdout:
        raise ValueError('unexpected witness mutation result\n' + bad.stdout)
    print('PASS rejected a substituted Future witness at the provider lowering equation')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kernels', action='store_true')
    parser.add_argument('--bundle', type=Path,
                        help='reuse an existing checked input + app bundle')
    options = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        if options.bundle is not None:
            return check(work, options.bundle.resolve(), options.kernels)
        bundle = work/'bundle'
        fixture = HERE.parents[1]/'resumable'
        subprocess.run([sys.executable, '-B', 'compiler/cli/scoped/check.py', '--core',
                        '--suspend', '--native', '-o', bundle, f'input={fixture}/input.rt',
                        f'app={fixture}/handled.rt'], check=True)
        check(work, bundle, options.kernels)


if __name__ == '__main__':
    main()
