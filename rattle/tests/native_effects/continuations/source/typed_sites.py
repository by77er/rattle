#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check the actual local reader lowering against site choices in the typed bodies."""
import argparse
import json
from pathlib import Path
import re
import tempfile

import receiver
from stack import HERE, elaborate, generate, need
from receiver import render


def sources(provider, client):
    if provider:
        yield 'Selected', generate(provider.read_bytes().decode(), client.read_bytes().decode())
        return

    yield from receiver.examples()
    root = HERE.parents[1] / 'resumable'
    provider = (root / 'input.rt').read_bytes().decode()
    app = (root / 'handled.rt').read_bytes().decode()
    # Five fresh receiver identities. Repeated values and differing
    # decimal widths prevent identification by payload or a fixed stride.
    body = 'input::parse()'
    for byte in [0, 255, 41, 41, 9]:
        body = ('handle { ' + body + ' } with { input::Input.read() => Some(' + str(byte)
                + '), }; input::parse()')
    yield 'Six', generate(provider, app.replace('input::parse()', body))


def write(work, cases):
    src = receiver.project(work)
    (src / 'TypedSites.antt').write_text((HERE / 'TypedSites.antt').read_text())
    names = []
    for name, modules in cases:
        # These strings also index StackSource.Pair. The typed bodies
        # include every function in the two files, not a call-site sample.
        _, _, left, right = texts(modules['StackWitness'])
        (work / 'input.rt').write_bytes(left.encode())
        (work / 'app.rt').write_bytes(right.encode())
        stem = receiver.interface(work)
        provider = render.bodies(render.collect(work / 'input.rt', crate='input', stack=True), header='stack')
        app = render.bodies(render.collect(work / 'app.rt', stack=True, dependencies=[stem]), header='stack')
        proof = receiver.claims(src, modules, provider, app)
        proof = proof.replace('pub checked :', 'abbrev pub checked :')
        proof = proof.replace('pub verified : paths', 'pub receivers : paths')
        proof = proof.replace('verified = ((refl, refl), refl)', 'receivers = ((refl, refl), refl)')
        proof = 'use TreeBudget.TypedSites as Sites\n' + proof + f'''
pub verified : Sites.verified checked {receiver.units(provider)} {receiver.units(app)}
unfolding TreeBudget.base.specs.Item.child_id
verified = (receivers, refl)
'''
        (src / f'{name}.antt').write_text(proof)
        names.append(name)
    (src / 'Lib.antt').write_text(''.join(f'pub mod {m}\n' for m in [
        'base', 'body', 'Codes', 'Grammar', 'Projection', 'StackSource', 'Spans',
        'Receivers', 'TypedSites', *names]))
    return names


def texts(witness):
    return [json.loads(line) for line in witness.splitlines() if line.strip().startswith('"// SPDX-')]


def move_site(proof, code, snippet, occurrence, operation):
    """Change only the location of the given typed action, leaving operands intact."""
    key = snippet.encode()
    positions = [m.start() for m in re.finditer(re.escape(key), code.encode())]
    start = positions[occurrence]
    site = f'start = {start}; length = {len(key)};'
    pattern = re.escape(site) + r' name = "[^"]*" \}\) \(S\.' + operation
    found, = re.finditer(pattern, proof)
    return proof[:found.start()] + proof[found.start():].replace(site, site.replace(str(start), str(start + 1), 1), 1)


def changes(src):
    triple = (src / 'Triple.antt').read_text()
    counted = (src / 'Counted.antt').read_text()
    _, _, lib, app = texts(triple)
    _, _, charged, _ = texts(counted)
    arm = 'S.construct 1 ((S.constant 0 29)'
    need(triple.count(arm) == 1, 'expected a unique typed inner arm')
    yield 'stale reply', triple.replace(arm, arm.replace('29', '7'))
    yield 'wrong constructor', triple.replace(arm, arm.replace('construct 1', 'construct 0'))
    yield 'wrong literal type', triple.replace(arm, arm.replace('constant 0', 'constant 1'))
    yield 'literal span', move_site(triple, app, 'Some(29)', 0, r'assign \d+ \(S.construct')
    yield 'restored receiver', move_site(triple, app, 'rattle_scope_site1_ref', -1, r'assign \d+ \(S.borrow')
    yield 'inner capture', move_site(triple, app, '&mut rattle_scope_site3', 0, r'assign \d+ \(S.borrow')
    yield 'middle bridge', move_site(triple, app, 'rattle_scope_site2_arm(rattle_scope_arg)', 0, 'call')
    yield 'publication borrow', move_site(triple, lib, 'rattle_scope_arg0', 1, r'assign \d+ \(S.borrow')
    yield 'helper borrow', move_site(triple, lib, 'rattle_scope_arg0', -1, r'assign \d+ \(S.borrow')
    yield 'charged write', move_site(counted, charged, '*calls += 1', 0, 'write')
    yield 'counter argument', move_site(counted, charged, 'read(calls, rattle_scope_arg0)', 0, r'assign \d+ \(S.borrow')
    duplicate = (src / 'Six.antt').read_text()
    app = texts(duplicate)[3]
    arm = '|_: ()| -> ::core::option::Option<u8> { Some(41) }'
    a, b, _ = [m.start() for m in re.finditer(re.escape(arm.encode()), app.encode())]
    # Keep even the nominal IDs and the literal equal. Attribute a
    # sibling's typed arm to a different, byte-identical expression.
    site = f'start = {b}; length = {len(arm)};'
    yield 'same reply, other owner', duplicate.replace(site, f'start = {a}; length = {len(arm)};')


def reject(work):
    src = work / 'src'
    lib = src / 'Lib.antt'
    labels = []
    with lib.open('a') as index:
        for i, (label, proof) in enumerate(changes(src)):
            name = f'Mutant{i}'
            index.write(f'pub mod {name}\n')
            (src / f'{name}.antt').write_text(proof)
            labels.append((name, label))
    result = elaborate(work, capture_output=True, text=True)
    log = result.stdout + result.stderr
    # Every mutant must still type-check the old receivers claim.
    failed = re.findall(r'/(Mutant\d+)\.antt:\d+:\d+: TypeMismatch: in `verified`', log)
    need(result.returncode and sorted(failed) == sorted(x for x, _ in labels)
         and log.count('TypeMismatch:') == len(labels)
         and all(f'{name}.antt: ' in log for name, _ in labels),
         'unexpected site diagnostics\n' + log[:2500])
    for _, label in labels:
        print('PASS retained receiver path, rejected', label)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--provider', type=Path)
    parser.add_argument('--client', type=Path)
    parser.add_argument('--mutations', action='store_true')
    parser.add_argument('--kernels', action='store_true')
    args = parser.parse_args()
    if bool(args.provider) != bool(args.client) or (args.mutations and args.provider):
        parser.error('supply both --provider and --client, or use default fixtures for --mutations')
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        names = write(work, sources(args.provider, args.client))
        result = elaborate(work, capture_output=True, text=True)
        need(not result.returncode, result.stdout + result.stderr)
        print('PASS original and emitted files, typed sites, receivers and arm results:', ', '.join(names))
        if args.kernels:
            receiver.kernels(work, names)
        if args.mutations:
            reject(work)


if __name__ == '__main__':
    main()
