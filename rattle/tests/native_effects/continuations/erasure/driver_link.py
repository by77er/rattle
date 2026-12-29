#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check the driver's Follows contract against coroutine lowering and placement.

Use the compiler interface stems matching build/effects via --headers. The
driver plan consumes a projection of Elaborated. Its Follows and Does
definitions and all the dependent lowering contracts are read verbatim,
apart from the module namespace. This does not assert that a compiler run
satisfied the driver's admission conditions or packed the final crate.
"""
import argparse
from pathlib import Path
import subprocess
import tempfile

from storage_link import ROOT, HERE, prepare, storage_command, check_kernels


def driver(work):
    prepare(work)
    base = ROOT/'compiler'
    headers = (base/'lower/src/headers.rt').read_text()
    (work/'headers.rt').write_text('use base::ItemId;\nuse mir::{PackedFunction, TermIndex};\n'
                                  + headers[headers.index('#[derive(Drop)]\npub enum Header'):headers.index('impl Signature')])
    with (work/'link.rt').open('a') as entry:
        entry.write('mod headers;\n')
    modules = {name: (base/'lower/specs'/f'{name}.antt').read_text()
               for name in ('BuiltIns', 'Constants', 'Declared', 'Foreign', 'Items', 'Layout',
                            'Making', 'OfImpls', 'Opens', 'Typing', 'Upcasts')}
    modules['Orders'] = (base/'lower/order/specs/Orders.antt').read_text()
    modules['Crossing'] = (base/'backend/abi/ffi/foreign/specs/Crossing.antt').read_text()
    modules['Bodies'] = (base/'elaborate/specs/Bodies.antt').read_text()
    # Only these three fields enter Plan.code. The contract below
    # quantifies over arbitrary lists rather than deriving elaboration.
    modules['Input'] = """from Prim.Native.Nat use ℕ
from Rattle.elaborate.specs.Bodies use Body
from Rattle.types.specs.Types.ItemHeader use Header
from std.List use List

pub record Elaborated : Type 0 where
  pub items : List Header
  pub strings : List (ℕ × List ℕ)
  pub bodies : List (ℕ × Body)
"""
    modules['Lowering'] = (base/'driver/specs/Lowering.antt').read_text()
    modules['Growth'] = (HERE/'Growth.antt').read_text()
    modules['DriverLink'] = (HERE/'DriverLink.antt').read_text()
    for name, text in modules.items():
        text = text.replace('Rattle.elaborate.specs.Types.Elaborated', 'Rattle.elaborate.specs.Input')
        for package in ('elaborate', 'field_order', 'foreign', 'lower', 'driver'):
            text = text.replace(f'Rattle.{package}.', 'Rattle.typed_link.')
        (work/f'{name}.antt').write_text(text)
    with (work/'Lib.antt').open('a') as lib:
        lib.write(''.join(f'pub mod {name}\n' for name in modules))


def check(work, headers, kernels, negative):
    driver(work)
    cmd = storage_command(work, headers)
    subprocess.run(cmd, cwd=ROOT, check=True)
    if not (work/'link.contracts.cache/Rattle-typed_link-specs.DriverLink.oantt').is_file():
        raise ValueError('missing driver placement evidence')
    print('PASS driver coroutine placement')
    if kernels:
        check_kernels(work, ['Rattle-typed_link-specs.Growth.items_grow',
                             'Rattle-typed_link-specs.DriverLink.coroutine',
                             'Rattle-typed_link-specs.DriverLink.from_code',
                             'Rattle-typed_link-specs.DriverLink.from_batches'])
    if negative:
        proof = work/'DriverLink.antt'
        source = proof.read_text()
        selected = 'functions_of id lowered.machine'
        if source.count(selected) != 3:
            raise ValueError('changed driver lookup proof')
        proof.write_text(source.replace(selected, 'functions_of 0 lowered.machine', 1))
        bad = cmd.copy()
        bad[bad.index('--output')+1] = work/'wrong.contracts'
        result = subprocess.run(bad, cwd=ROOT, capture_output=True, text=True)
        errors = result.stderr + result.stdout
        if not result.returncode or not all(term in errors for term in ('DriverLink.antt', 'expected')):
            raise ValueError('unexpected creator mutation result\n' + errors[-1400:])
        print('PASS publishing the methods under a different creator was rejected')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--headers', type=Path)
    parser.add_argument('--kernels', action='store_true')
    parser.add_argument('--negative', action='store_true')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        check(Path(folder), args.headers.resolve() if args.headers else None, args.kernels, args.negative)
