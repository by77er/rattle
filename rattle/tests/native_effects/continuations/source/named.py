#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check both named handler operands and the transferred byte."""
import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from check import HERE, ROOT, Q, check_bundle, lower, need, project, render_route, seq


def propose(source, bundle=None):
    program = lower.Program(source)
    code = program.emit()
    if bundle:
        check_bundle(bundle, program, dict(code=code, routes=program.routes))
    x, y = re.findall(r'Slot { byte: ([0-9]+) }', source)
    rows, sites = [], []
    for f in program.functions.values():
        entries = seq(f'({Q(k)}, {Q(v)})' for k, v in sorted(f.row.items()))
        rows.append(f'({Q(f.name)}, {entries})')
        for s in f.sites:
            sites.append(f'(site {Q(f.name)} {Q(s.target)} {Q(s.operation)} {s.node.start} {s.args.end})')
    routes = seq(render_route(r, code, parallel=True) for r in program.routes)
    return f'''from direct.Named use Checked, copied
from direct.Grammar use octet
from direct.Projection use site, route, bind
from std.Bool use true, false
from std.List use [], ◌∷◌
from std.Path use refl

abbrev pub client : Checked
    {Q(source)}
    {Q(code)}
    {seq(rows)}
    {seq(sites)}
    {routes}
client = copied (octet {x} refl) (octet {y} refl)
'''


def run(root, source, bundle, kernels, mutations):
    target = project(root)
    shutil.copyfile(HERE / 'Named.antt', target.parent / 'Named.antt')
    with (target.parent / 'Lib.antt').open('a') as lib:
        lib.write('pub mod Named\n')
    proof = propose(source, bundle)
    target.write_text(proof)
    cache = root / 'cache'
    cmd = [os.environ.get('ANTT', ROOT / 'build/antt'), 'check', '-j', '1', target.parent]
    env = dict(os.environ, ANTT_CACHE_DIR=str(cache))
    subprocess.run(cmd, check=True, env=env)
    if kernels:
        names = ['direct.Named.' + k for k in ('bindings', 'result', 'paused', 'copied_byte', 'recover')]
        names.append('direct.Witness.client')
        checker = os.environ.get('ANTT_CORE', ROOT / 'build/cargo/release/antt-core')
        out = subprocess.check_output([checker, '--kernel', 'both', '--hashes', '--allow-native-ext',
                                       'nat,char,string', *[v for n in names for v in ('--show', n)], cache],
                                      text=True)
        lines = out.splitlines()
        need({'kernel: new', 'kernel: proved', 'passed'} <= set(lines)
             and sum(s.endswith('axioms: none') for s in lines) == len(names)
             and not re.search('not checked: [1-9]', out), 'incomplete kernel pass')
        for line in lines:
            if line.startswith(('kernel:', 'checked:', '-- content hash of the statement of ', '-- it rests on ', 'passed')):
                print(line)
    if mutations:
        for old, new in [('Source.read()', 'Destination.read()'),
                         ('copy(rattle_scope_2, rattle_scope_1)', 'copy(rattle_scope_1, rattle_scope_2)'),
                         ('rattle_scope_2 = &mut destination', 'rattle_scope_2 = &destination'),
                         ('("Destination", true)', '("Destination", false)'),
                         ('"Source" "read"', '"Destination" "read"'),
                         ('"copy" "copy"', '"copy" "read"'),
                         ('Store::put(rattle_scope_arg0', 'Store::put(rattle_scope_arg1')]:
            need(old in proof, 'missing mutation target ' + old)
            target.write_text(proof.replace(old, new, 1))
            result = subprocess.run(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            need(result.returncode and re.search(r'Witness.antt:\d+:\d+: .*client', result.stdout),
                 'unexpected mutation result ' + new + result.stdout[-500:])
            print('rejected', new)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, nargs='?', default=HERE.parents[1] / 'scoped/instances.rt')
    parser.add_argument('--bundle', type=Path)
    parser.add_argument('--kernels', action='store_true')
    parser.add_argument('--mutations', action='store_true')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp), args.source.read_bytes().decode('ascii'), args.bundle, args.kernels, args.mutations)
