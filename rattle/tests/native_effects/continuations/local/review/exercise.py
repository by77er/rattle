#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Rebuild a charged local review, run the binary and challenge the proofs."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
sys.path.insert(0, str(ROOT / 'compiler/cli/scoped'))
from combined import LocalProgram

COMPILER = ROOT / 'build/effects'
CORE = Path('bazel-bin/library/core/core')
LOGIC = ROOT / 'compiler/cli/requests/tests/logic.args'
MODEL = ROOT / 'tests/native_effects/semantics/src'
COMMON = ['--crate-name', 'review', '--threads', '1']
CLAIMS = [
    'Rattle-review-crate-theorems.quote',
    'Rattle-review-crate-theorems.process',
    'Rattle-review-crate-proofs.quote-returns',
    'Rattle-review-crate-proofs.quote-returns-in_err-payment-clause-unnamed-2',
    'Rattle-review-specs.Bridge.measured',
    'Rattle-review-specs.LocalTransfer.exact',
]


def prepare(work):
    # The standalone model imports its sibling by package name. Within
    # a Rattle theorem the same module lives under the crate's specs.
    for name in ('Continuations.antt', 'LocalTransfer.antt'):
        text = (MODEL / name).read_text()
        (work / name).write_text(text.replace('from effects.', 'from Rattle.review.specs.'))
    source = work / 'review.rt'
    source.write_text(LocalProgram((HERE / 'review.rt').read_text()).emit())
    return source


def theorem(work, source):
    modules = [HERE / 'specs/Lib.antt', HERE / 'specs/Bridge.antt',
               work / 'Continuations.antt', work / 'LocalTransfer.antt']
    specs = [part for f in modules for part in ('--spec', f'{f.name}={f}')]
    return [COMPILER, 'theorem', *COMMON, '--library-crates', 'core',
            '--interface', CORE.with_suffix('.rti'), '--codegen-interface', CORE.with_suffix('.rtc'),
            '--contracts', CORE.with_suffix('.contracts'), '--untracked',
            *LOGIC.read_text().splitlines(), *specs, '--antt', f"Lib.antt={HERE / 'proofs/Lib.antt'}",
            '--output', source.with_suffix('.theorem'), source]


def native(work):
    host = [*LOGIC.read_text().splitlines()[:-2], '--logic', 'RattleLinuxHost=logic/linux/host/src',
            '--checked-logic', 'bazel-bin/bazel/checked_linux_logic']
    host[1] = 'bazel-bin/bazel/linux_logic.hashes'
    binary = work / 'checked'
    subprocess.run([COMPILER, 'verdict', *COMMON, '--output', binary, *host,
                    CORE.with_suffix('.theorem'), work / 'review.theorem'], check=True)
    if binary.with_suffix('.axioms').exists():
        raise ValueError('conditional native verdict')
    subprocess.run([binary], timeout=10, check=True)
    print('approved 41 at count 254, refused 42 at 255 without changing the accepted payment')


def kernels(work):
    tool = os.environ.get('ANTT_CORE', ROOT / 'build/cargo/release/antt-core')
    selected = [arg for name in CLAIMS for arg in ('--show', name)]
    cmd = [tool, '--kernel', 'both', '--hashes', '-j', '1', '--process-memory', '5GiB',
           '--step-limit', '400000000000', '--memory-limit', '256GiB', '--arena-nodes', '4000000000',
           '--allow-native-ext', 'nat,char,string', '--allow-axioms', 'Prim.Axiom.lem,Prim.Axiom.ac',
           *selected, 'bazel-bin/bazel/checked_logic', CORE.with_suffix('.contracts.cache'),
           work / 'review.theorem.cache']
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True) as process:
        report = []
        for line in process.stdout:
            if line.startswith(('kernel:', 'checked:', '-- content hash of the statement of ',
                                '-- it rests on ', 'passed')):
                report.append(line.rstrip())
            if 'not checked:' in line and 'not checked: 0 ' not in line:
                raise ValueError(line)
        if process.wait():
            raise ValueError('kernel check failed')
    print(*report, sep='\n')
    if (not {'kernel: new', 'kernel: proved', 'passed'} <= set(report)
            or sum(line.endswith('axioms: none') for line in report) != len(CLAIMS)):
        raise ValueError('incomplete kernel report')


def mutations(work, source):
    edits = [
        ('missing', '*calls += 1;', '', 'end-calls'),
        ('duplicate', '*calls += 1;', '*calls += 1; *calls += 1;', 'end-calls'),
        ('payload', 'rattle_scope_payload = (amount)', 'rattle_scope_payload = (0u8)', 'FnMut.post'),
        ('reply', '*accepted = payment;', '*accepted = amount;', 'end-accepted'),
    ]
    text = source.read_text()
    for label, before, after, expected in edits:
        if text.count(before) != 1:
            raise ValueError(f'stale mutation {label}')
        changed = work / f'{label}.rt'
        changed.write_text(text.replace(before, after))
        result = subprocess.run(theorem(work, changed), capture_output=True, text=True)
        if not result.returncode or expected not in result.stderr:
            raise ValueError(f'{label}: unexpected compiler response\n{result.stderr}')
        print(f'{label} rejected by {expected}')


def check(work, dual):
    source = prepare(work)
    subprocess.run(theorem(work, source), check=True)
    native(work)
    mutations(work, source)
    if dual:
        kernels(work)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kernels', action='store_true')
    opts = parser.parse_args()
    os.chdir(ROOT)
    with tempfile.TemporaryDirectory() as directory:
        check(Path(directory), opts.kernels)
