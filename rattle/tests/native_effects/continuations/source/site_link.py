#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Certify a cross-crate reader from two original files through the linked typed bodies."""
import argparse
from pathlib import Path
import re
import subprocess
import tempfile

import native_read
import receiver
from receiver import render
from shadow import link
from stack import ROOT, elaborate, generate, need, write
from storage import quotation
from reader_sites import sources, texts


def original(provider, client):
    if provider is None:
        witness = next(program for name, program in sources(None, None) if name == 'Six')
        return texts(witness['StackWitness'])[:2]
    paths = [file.resolve(strict=True) for file in (provider, client)]
    need(all(file.is_file() for file in paths), 'expected original provider and client files')
    need(not paths[0].samefile(paths[1]), 'expected distinct source files')
    return [p.read_bytes().decode() for p in paths]


def prepare(work, originals):
    work.mkdir()
    provider, app = originals
    # Reject unsupported syntax before compiling the candidate. Both
    # original strings and both generated files index the same tree.
    grammar = work / 'grammar'
    grammar.mkdir()
    modules = generate(provider, app)
    write(grammar, modules)
    result = elaborate(grammar, text=True, capture_output=True)
    need(not result.returncode, 'unsupported reader source\n' + (result.stdout + result.stderr)[:1200])
    a, b, left, right = texts(modules['StackWitness'])
    need([a, b] == list(originals), 'incorrect source witness')
    raw = [work / 'provider.source.rt', work / 'client.source.rt']
    emitted = [work / 'input.rt', work / 'app.rt']
    for file, text in zip(raw + emitted, [a, b, left, right], strict=True):
        file.write_bytes(text.encode())
    return raw, emitted


def compile_units(work):
    tool = ROOT / 'build/effects'
    core = ROOT / 'bazel-bin/library/core/core'
    logic = (ROOT / 'compiler/cli/requests/tests/logic.args').read_text().splitlines()
    stem = receiver.interface(work)
    contracts = ['--contracts', core.with_suffix('.contracts')]
    files = ['--interface', core.with_suffix('.rti'), '--codegen-interface', core.with_suffix('.rtc')]
    theorems = []
    for name in ('input', 'app'):
        args = ['--threads', '1', '--crate-name', name, '--library-crates', 'core', *files, *logic, *contracts]
        code = work / (name + '.rt')
        proof = work / (name + '.theorem')
        if name == 'input':
            subprocess.run([tool, 'contracts', *args, '--untracked', '--output', work / 'input.contracts', code],
                           check=True)
            contracts.extend(['--contracts', work / 'input.contracts'])
            args.extend(contracts[-2:])
        subprocess.run([tool, 'theorem', *args, '--untracked', '--antt', 'Lib.antt=effects/proofs/Lib.antt',
                        '--output', proof, code], check=True)
        subprocess.run([tool, 'typing', *args, '--output', work / (name + '.typing'), proof], check=True)
        theorems.append(proof)
        if name == 'input':
            files.extend(['--interface', stem.with_suffix('.rti'), '--codegen-interface', stem.with_suffix('.rtc')])
    subprocess.run([tool, 'verdict', '--threads', '1', '--crate-name', 'app', *link.placement.linux_logic(),
                    '--output', work / 'app', core.with_suffix('.theorem'), *theorems], check=True)
    need(not (work / 'app.axioms').exists(), 'conditional application verdict')
    return theorems


IMPORTS = '''from Prim.Native.String use String
from std.Bool use true
from std.Path use subst⁻¹
from TreeBudget.Codes use roundtrip
from TreeBudget.StackWitness use checked
from TreeBudget.Receivers use paths
use TreeBudget.TypedSites as Sites
use TreeBudget.TypedHistory as Prediction
use TreeBudget.SourceRun as X
'''


def stage(work, raw, emitted, provider):
    units = render.bodies(render.collect(emitted[0], crate='input', stack=True), header='stack')
    client = render.bodies(render.collect(emitted[1], stack=True, dependencies=[provider]), header='stack')
    libs = [('input', units)]
    src = link.placement.modules(work, quotation(units + client), proof=None)
    proof = IMPORTS + link.coverage(client, libs)
    proof += link.with_source(src, raw, emitted, libs, client).split('pub dispatch :')[0]
    # Exclude a vacuous correspondence between a failed lowering and a
    # missing definition. Static initializers have separate positive claims.
    ids = [item['stack'][0][0] for item in units + client]
    need(len(ids) == len(set(ids)), 'duplicate typed item')
    for key in ids:
        need(f'pub linked_{key} :' in proof, 'missing linked function')
        if f'pub constant_{key} :' not in proof:
            proof += f'''
pub found_{key} : (elim (linked.functions {key}) [ none ↦ false | some _ ↦ true ]) ≡ true
found_{key} = refl
'''
    values = re.findall(rb'input::Input\.read\(\) => Some\(([0-9]+)\)', raw[1].read_bytes())
    charged = b'charges calls' in raw[0].read_bytes()
    if not charged:
        imports, dynamic = native_read.stage(src, units, client, values)
        proof = imports + proof + dynamic
    expected = int(int(values[-1]) != 41)
    proof += f'''
pub status : (X.source checked).exit ≡ {expected}
status = refl
pub publications : (X.source checked).quantity ≡ {len(values)}
publications = refl
'''
    (src / 'Coverage.antt').write_text(proof)
    goals = re.findall(r'^pub (\w+) :', proof, re.M)
    need({'typed_sites', 'typed_tree', 'typed_history', 'typed_action', 'status', 'publications'} <= set(goals),
         'missing source or typed history claim')
    if not charged:
        required = {'native_read', 'complete_read', 'regular', 'machine', 'guaranteed_read'}
        required.update({'schedules', 'limit', 'clean', 'preservation', 'all_read'})
        required.update(f'{step}_Site{i + 1}' for i in range(len(values))
                        for step in ('execution', 'wrapper'))
        need(required <= set(goals), 'missing uncharged reader dispatch proof')
    return src, goals, expected, len(values), len(ids)


def reject(root, originals, proofs):
    good = root / 'good'
    src = good / 'src'
    file = src / 'Coverage.antt'
    original = file.read_text()
    try:
        file.write_text(original + native_read.wrong_claims())
        result = link.placement.verdict(good, src, 'wrong', proofs)
        log = result.stdout
        need(result.returncode and not (good / 'wrong').exists() and log.count('error:') == 6
             and all(marker in log for marker in ('parse_log_Site4', 'edge_Site3 slot.target',
                                                 'witness = edge_Site4.witness',
                                                 'standard_trace) ≡ 65', 'Frames.operations (λ ', '4096) 6',
                                                 'Frames.finish Slots.regular 6')),
             'unexpected dispatch diagnostics\n' + log[:1200])
    finally:
        file.write_text(original)
    print('PASS rejected a same-reply adapter, wrong pointer operand and wrong FnMut witness')
    print('PASS rejected a missing access, substituted placement and live inner wrapper')
    # A valid extra item is still outside this closed grammar.
    try:
        prepare(root / 'unsupported', [originals[0], originals[1] + '\nfn spare() -> u8 { 0 }\n'])
    except ValueError as e:
        need('unsupported reader source' in str(e), str(e))
    else:
        raise ValueError('extra helper accepted')
    print('PASS rejected unsupported source item')
    changed = re.sub(r'=> Some\(0\),', '=> Some(1),', originals[1], count=1)
    need(changed != originals[1], 'stale hidden reply control')
    bad = root / 'bad'
    raw, emitted = prepare(bad, [originals[0], changed])
    stale = emitted[1].read_bytes()
    emitted[1].write_bytes((root / 'good/app.rt').read_bytes())
    try:
        stage(bad, raw, emitted, root / 'good/input')
    except ValueError as e:
        need('lowered units changed before source verification' in str(e), str(e))
    else:
        raise ValueError('stale generated client accepted')
    print('PASS rejected stale emitted bytes')
    # The changed source, emission and typed bodies now agree. Keep the
    # original native theorem. The differing linked arm must be caught.
    raw, emitted = prepare(root / 'different', [originals[0], changed])
    need(emitted[1].read_bytes() == stale, 'non-reproducible emission')
    other = root / 'different'
    src, _, _, _, _ = stage(other, raw, emitted, root / 'good/input')
    result = link.placement.verdict(other, src, 'stale', proofs)
    log = result.stdout
    need(result.returncode and not (other / 'stale').exists() and 'error:' in log
         and 'lower_function' in log and 'linked.functions' in log,
         'unexpected stale theorem diagnostics\n' + log[:1200])
    print('PASS rejected changed hidden arm against original native theorem')


def run(root, originals, kernels, mutations):
    good = root / 'good'
    raw, emitted = prepare(good, originals)
    proofs = compile_units(good)
    src, goals, expected, depth, total = stage(good, raw, emitted, good / 'input')
    result = link.placement.verdict(good, src, 'checked', proofs)
    need(not result.returncode and link.AUDIT in result.stdout.splitlines()
         and not (good / 'checked.axioms').exists()
         and (good / 'checked.cache/TreeBudget.Coverage.oantt').is_file(), 'uncertified\n' + result.stdout)
    binary = good / 'checked'
    need(binary.read_bytes() == (good / 'app').read_bytes(), 'proof changed the executable')
    need(subprocess.run([binary], timeout=15).returncode == expected, 'exit disagrees with source')
    print(f'PASS {depth} scopes, {total} typed items, {len(goals)} linked claims, unchanged binary, exit {expected}')
    if kernels:
        caches = [good / f for f in ('input.contracts.cache', 'input.theorem.cache', 'app.theorem.cache')]
        link.placement.kernels(good, goals=(), coverage_goals=goals, caches=caches)
    if mutations:
        reject(root, originals, proofs)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--provider', type=Path)
    parser.add_argument('--client', type=Path)
    parser.add_argument('--mutations', action='store_true')
    parser.add_argument('--kernels', action='store_true')
    args = parser.parse_args()
    if bool(args.provider) != bool(args.client) or (args.provider and args.mutations):
        parser.error('supply both --provider and --client, or run --mutations on the default program')
    need(Path.cwd() == ROOT, 'run from rattle/')
    try:
        with tempfile.TemporaryDirectory() as temp:
            run(Path(temp), original(args.provider, args.client), args.kernels, args.mutations)
    except (OSError, ValueError) as err:
        parser.error(str(err))
