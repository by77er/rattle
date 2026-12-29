#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check a typed quotation against compiler storage and numbering contracts."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from render import ROOT, bodies, collect, render
import stored
from verify import make_input, make_handled


def write_modules(work, facts, *, mutate=False):
    lower = ROOT / 'compiler/lower'
    names = []

    def put(name, source):
        names.append(name)
        (work / (name + '.antt')).write_text(
            source.replace('Rattle.lower.specs.', 'Rattle.typed_link.specs.'))

    for name in ['Known', 'BuiltIn', 'Terms', 'Order']:
        put(name, (lower / 'specs' / (name + '.antt')).read_text())
    put('Build', (lower / 'tests/statement/specs/Build.antt').read_text())
    # Lower's other definitions need MIR contracts. Import only the two
    # blocks we use, verbatim, with their dependencies.
    low = (lower / 'specs/Lowers.antt').read_text()
    put('Lowers', '''from Prim.Native.Nat use ℕ
use Rattle.body.specs.Meaning as body
use Rattle.body.specs.Syntax
use Rattle.body.specs.Types
from Rattle.body.specs.Types.Function use Function
from Rattle.body.specs.Types.FunctionCoroutine use Coroutine
from Rattle.lower.specs.Known use Known
from Rattle.lower.specs.Order use coroutine_uses, listing_of
from Rattle.lower.specs.Terms use Listing, number, table_of
from Rattle.types.types use table-Ty as Ty
from std.List use List
''' + low[low.index('mod _ (known : Known)'):low.index('  abbrev pub typed_with')]
        + low[low.index('abbrev pub typed_coroutine_with'):low.index('unfoldable pub coroutine_lowering_with')])

    put('Quoted', compiler_quote(facts, mutate))
    put('Raw', stored.IMPORTS + ''.join(map(stored.raw, bodies(facts))))
    put('Lib', ''.join(f'pub mod {name}\n' for name in names))
    (work / 'link.rt').write_text('#![targets("x86_64-linux")]\n')


def compiler_quote(facts, mutate=False):
    # Compiler contracts keep text_of opaque. Use their interpretation
    # of the names for this check instead of the verdict's string literals.
    quoted = re.sub(r'"\w*!?"', r'(text_of (codes \g<0>))', render(facts))
    if mutate:
        quoted, count = re.subn(r'T\.inferred', '(T.declared 0)', quoted, count=1)
        if not count:
            raise ValueError('expected an inferred lifetime')
    return 'from RattleLemmas.Text use text_of, codes\n' + quoted


def command(work):
    logic = (ROOT / 'compiler/cli/requests/tests/logic.args').read_text().splitlines()
    logic[logic.index('--logic-hashes') + 1] = 'bazel-bin/compiler/front_logic.sources.hashes'
    logic[logic.index('--checked-logic') + 1] = 'bazel-bin/compiler/front_logic'
    logic.extend(['--logic', 'RattleLinuxHost=logic/linux/host/src'])
    front = (ROOT / 'compiler/BUILD.bazel').read_text().split('name = "front_logic",')[1].split('}')[0]
    for path, name in re.findall(r'"//([^"]+)": "([^"]+)"', front):
        logic.extend(['--logic', f'{name}={path}/src'])
    core = 'bazel-bin/library/core/core'
    args = ['--interface', core + '.rti', '--codegen-interface', core + '.rtc']
    libraries = ['core', 'os', 'access', 'global', 'heap', 'alloc', 'std']
    for base, crates in [('library', libraries), ('compiler', ['body', 'types', 'limits', 'base'])]:
        for crate in crates:
            args.extend(['--contracts', f'bazel-bin/{base}/{crate}/{crate}.contracts'])
    for module in sorted(work.glob('*.antt')):
        args.extend(['--antt', f'{module.name}={module}'])
    return [os.environ.get('RATTLE', ROOT / 'build/effects'), 'contracts', '--threads', '1',
            '--crate-name', 'typed_link', '--library-crates', ','.join(libraries),
            *logic, *args, '--output', work / 'link.contracts', '--untracked', work / 'link.rt']


def fixtures(work):
    source, runtime = make_input(work)
    facts = collect(ROOT / 'tests/native_effects/correspondence/loans.rt')
    facts += collect(source, crate='input', dependencies=[runtime])
    client, provider = make_handled(work, source, runtime)
    facts += collect(client, dependencies=[runtime, provider])
    if len(bodies(facts)) != 4:
        raise ValueError('expected tick, choose, parse and its handler client')
    nested = work / 'nested.rt'
    subprocess.run([sys.executable, '-B', ROOT / 'compiler/cli/scoped/suspend.py',
                    '--crate', 'app', ROOT / 'tests/native_effects/resumable/nested.rt',
                    '-o', nested], check=True)
    nested_facts = collect(nested, dependencies=[runtime])
    if sorted(len([row for row in group['stmt'] if row[4] == 'await'])
              for group in bodies(nested_facts)) != [1, 1, 3]:
        raise ValueError('expected two handler blocks and three combine suspensions')
    reservation = work / 'reservation.rt'
    subprocess.run([sys.executable, '-B', ROOT / 'compiler/cli/scoped/suspend.py',
                    '--crate', 'refinement', ROOT / 'tests/native_effects/refinement/main.rt',
                    '-o', reservation], check=True)
    service = collect(reservation, crate='refinement', dependencies=[runtime])
    sites = [sum(stmt[4] == 'await' for stmt in body['stmt']) for body in bodies(service)]
    if sites != [1] * 5:
        raise ValueError('expected reserve, classify and their three handler blocks')
    requests = collect(ROOT / 'effects/resumable/src/lib.rt', crate='resumable')
    generic = bodies(requests)
    if len(generic) != 2 or any(len(body['parameter']) != 4 or body['frame'][0][-2] == body['frame'][0][-1]
                                for body in generic):
        raise ValueError('expected both generic request methods and their initial cancellation paths')
    return facts + nested_facts + service + requests


def check(work, negative):
    facts = fixtures(work)
    write_modules(work, facts)
    subprocess.run(command(work), cwd=ROOT, check=True)
    if not (work / 'link.contracts.cache/Rattle-typed_link-specs.Raw.oantt').is_file():
        raise ValueError('the raw storage proofs were not checked')
    print('PASS compiler storage and typed_coroutine_with for tick, choose, parse, handled, nested, reservation and resumable')
    if negative:
        write_modules(work, facts, mutate=True)
        result = subprocess.run(command(work), cwd=ROOT, capture_output=True, text=True)
        log = result.stderr + result.stdout
        expected = ['Raw.antt:', 'link_', 'typed_coroutine_with', 'declared 0', 'inferred']
        if not result.returncode or not all(fragment in log for fragment in expected):
            raise ValueError(f'expected typed equality rejection, got {log}')
        print('PASS rejected a changed lifetime before erasure')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--negative', action='store_true', help='also mutate a source lifetime')
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp), parser.parse_args().negative)
