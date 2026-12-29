#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check a Stock handler borrowed across a Carrier suspension, including refusal."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
SOURCE = HERE / 'freight.rt'
EMITTED = HERE / 'freight.emitted.rt'


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(path):
    print(path.name, hashlib.sha256(path.read_bytes()).hexdigest())


def lower(root):
    sys.path.insert(0, str(root / 'compiler/cli/scoped'))
    import combined
    import source_inventory

    program = combined.Program(SOURCE.read_bytes().decode('ascii'))
    need(program.emit().encode('ascii') == EMITTED.read_bytes(), 'stale emitted fixture')
    digest(SOURCE)
    digest(EMITTED)
    direct = program.direct.routes
    suspended = source_inventory.inventory([program])['crates']['app']['routes']
    need(all(r['mixed'] for r in direct + suspended), 'not a mixed route')
    need([(r['function'], r['method'], r['call_order'], r['slot'], r['receiver'])
          for r in direct if r['key'] == 'Stock'] == [
              ('fulfill', 'reserve', 0, 0, 'rattle_direct_arg0'),
              ('fulfill', 'dispatch', 2, 0, 'rattle_direct_arg0'),
              ('place', 'fulfill', 0, -1, 'rattle_direct_arg0'),
              ('place', 'release', 1, 0, 'rattle_direct_arg0'),
              ('order', 'place', 0, -1, 'rattle_direct_1'),
          ] and len(direct) == 5, 'Stock forwarding or receiver changed')
    need([(r['function'], r['method'], r['receiver'], r['elided'])
          for r in suspended if r['key'] == 'Carrier.quote'] == [
              ('shipping', 'request', 'rattle_scope_arg0', True),
              ('fulfill', 'shipping', 'rattle_scope_arg0', False),
              ('place', 'fulfill', 'rattle_scope_1_borrow', False),
          ] and len(suspended) == 3, 'Carrier forwarding or receiver changed')
    print('Stock routes 5, Carrier routes 3, await sites 2')


def kernels(root, cache):
    checker = os.environ.get('ANTT_CORE', root / 'build/cargo/release/antt-core')
    names = ('Orders.accepted', 'Orders.declined', 'Orders.unavailable',
             'Orders.charges', 'Orders.every_order', 'Grammar.source', 'Grammar.emitted')
    selected = [word for name in names for word in ('--show', 'Freight.' + name)]
    result = subprocess.run([checker, '--kernel', 'both', '-j', '1', '--hashes',
                             '--allow-native-ext', 'nat,char,string', *selected, cache],
                            check=True, capture_output=True, text=True)
    lines = result.stdout.splitlines()
    need({'kernel: new', 'kernel: proved', 'passed'} <= set(lines)
         and sum(s.endswith('axioms: none') for s in lines) == len(names)
         and not any('not checked:' in s and 'not checked: 0' not in s for s in lines),
         'incomplete kernel pass')
    for line in lines:
        if line.startswith(('kernel:', 'checked:', '-- content hash of the statement of ',
                            '-- it rests on ', 'passed')):
            print(line)


def model(root, folder, mutations, dual):
    src = folder / 'src'
    cache = folder / 'cache'
    src.mkdir()
    (folder / 'antt-project.json').write_text(json.dumps({
        'name': 'Freight',
        'mounts': {'std': str(root / 'antt/lib'), 'native': str(root / 'antt/lib/native')},
        'native-extensions': ['nat', 'char', 'string'],
    }))
    shutil.copy(HERE.parents[1] / 'semantics/src/Continuations.antt', src / 'Continuations.antt')
    shutil.copy(HERE / 'Freight.antt', src / 'Orders.antt')
    shutil.copy(HERE / 'FreightGrammar.antt', src / 'Grammar.antt')
    (src / 'Lib.antt').write_text('pub mod Continuations\npub mod Orders\npub mod Input\npub mod Grammar\n')
    inputs = {'source': SOURCE.read_bytes().decode('ascii'),
              'emitted': EMITTED.read_bytes().decode('ascii')}

    def check(data, bad=None):
        (src / 'Input.antt').write_text('from Prim.Native.String use String\n' + ''.join(
            f'abbrev pub {name} : String\n{name} = {json.dumps(text)}\n'
            for name, text in data.items()))
        result = subprocess.run([root / 'build/antt', 'check', '-j', '1', src],
                                env=dict(os.environ, ANTT_CACHE_DIR=str(cache)),
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if bad:
            need(result.returncode and f'TypeMismatch: in `{bad}`' in result.stdout, result.stdout)
        else:
            need(not result.returncode and '0 not,' in result.stdout, result.stdout)

    check(inputs)
    if mutations:
        cases = [
            ('source', 'perform Stock.release();', ''),
            ('source', 'Some(475)', 'Some(476)'),
            ('source', '8, 0, 0, 5, 0', '8, 0, 0, 4, 0'),
            ('emitted', 'Stock::dispatch(rattle_direct_arg0', 'Stock::dispatch(other'),
            ('emitted', 'shipping(grams, rattle_scope_arg0).await', 'shipping(grams, rattle_scope_arg0)'),
            ('emitted', 'self.held = 0;', 'self.held = 1;'),
        ]
        for name, old, new in cases:
            need(old in inputs[name], 'mutation missed')
            check({**inputs, name: inputs[name].replace(old, new, 1)}, name)
        check(inputs)
        print(f'{len(cases)} source/emitted mutations rejected')
    print('C1 traces, all 256 quantities and source/emitted receipts passed')
    if dual:
        kernels(root, cache)


def native(root, output):
    subprocess.run([sys.executable, '-B', root / 'compiler/cli/scoped/check.py',
                    '--core', '--suspend', '--native', '--emit-mir', f'app={SOURCE}',
                    '-o', output], cwd=root, check=True)
    linkage(root, output)


def linkage(root, output):
    sys.path.insert(0, str(root / 'compiler/cli/requests'))
    from tap import AUDIT, linux_logic

    need((output / 'app/src/freight.rt').read_bytes() == EMITTED.read_bytes(),
         'native build did not consume the checked emission')
    checked = output / 'checked'
    need(not (checked / 'app.axioms').exists(), 'conditional executable')
    for path in (output / 'app.ir', output / 'app.frames', checked / 'Lib.antt', checked / 'app'):
        digest(path)
    subprocess.run([checked / 'app'], check=True)
    print('native exit 0')

    # Keep the original companion intact. Recheck its claims and the
    # additional receiver equations together on the same linked program.
    linked = output / 'stock'
    linked.mkdir()
    module = linked / 'Lib.antt'
    module.write_bytes((checked / 'Lib.antt').read_bytes() + b'\n' +
                       (HERE / 'FreightLoan.antt').read_bytes())
    result = subprocess.run([os.environ.get('RATTLE', 'build/effects'), 'verdict',
                             '--threads', '1', '--crate-name', 'app', '--output', linked / 'app',
                             '--antt', f'Lib.antt={module}', *linux_logic(),
                             'bazel-bin/library/core/core.theorem',
                             output / 'resumable/resumable.theorem', output / 'app/app.theorem'],
                            cwd=root, capture_output=True, text=True)
    (linked / 'audit.log').write_text(result.stderr)
    need(not result.returncode and AUDIT in result.stderr.splitlines(), result.stderr)
    need(not (linked / 'app.axioms').exists(), 'conditional receiver verdict')
    need((linked / 'app').read_bytes() == (checked / 'app').read_bytes(), 'executable changed')
    print('forwarded_stock, stock_recovery, stock_release checked, identical executable')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--mutations', action='store_true')
    parser.add_argument('--kernels', action='store_true')
    parser.add_argument('--native', type=Path, metavar='NEW_OUTPUT')
    args = parser.parse_args()
    root = args.root.resolve()
    lower(root)
    with tempfile.TemporaryDirectory() as temp:
        model(root, Path(temp), args.mutations, args.kernels)
    if args.native:
        native(root, args.native.absolute())
