#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Quote two synchronous units. The kernel compares the entire input and output texts."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(ROOT / 'compiler/cli/scoped'))
from combined import LocalProgram
from source_inventory import collect

# Match an actual invocation, excluding the enclosing ? and the publication block.
CALL = re.compile(rb'(rattle_scope_arg0\(RattleScopeOp5_Input_read, rattle_scope_payload\)'
                  rb'|(?:input::parse|read)\((?:calls, )?(rattle_scope_(?:arg\d+|site\d+_ref))\))')


def q(s):
    return json.dumps(s, ensure_ascii=False)


def seq(xs):
    return '(' + ' ∷ '.join([*xs, '[]']) + ')'


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def quote(unit, origins):
    obs = collect(unit.suspended, origins)
    op, = obs['operations'].values()
    code = unit.emit().encode()
    sites, scopes, rows = [], [], []
    counter = op['counter'] or ''

    def visit(owner, plan, env):
        for site in plan['sites']:
            need(not site['boxed'], 'unexpected boxed site')
            key, = site['keys']
            sites.append((site['byte_start'], site['byte_end'], owner, site['target'], key, env))
        for scope in plan['scopes']:
            arm, = scope['arms']
            need(not (arm['mandatory'] or arm['forward'] or scope['exits'] or scope['awaits']),
                 'unsupported handler form')
            i = len(scopes) + 1
            inside = scope['inside']
            row = seq(map(q, inside['row']))
            scopes.append(f"(scope {i} {scope['byte_start']} {scope['byte_end']} {q(arm['key'])} {row})")
            visit(owner, inside, [i, *env])

    for owner, fn in obs['functions'].items():
        rows.append(f"({q(owner)}, {seq(map(q, fn['plan']['row']))})")
        visit(owner, fn['plan'], [])

    observed = []
    for (a, b, owner, target, key, env), call in zip(sorted(sites), CALL.finditer(code), strict=True):
        receiver = (call[2] or b'rattle_scope_arg0').decode()
        cost = int(code[:call.start()].endswith(b'*calls += 1; '))
        observed.append(f'(site {q(owner)} {q(target)} {q(key)} {q(receiver)} {seq(map(str, env))}'
                        f' {a} {b} {call.start()} {call.end()} {cost})')
    return (f"(unit {q(op['operation'])} {q(op['payload'])} {q(op['reply'])} {q(counter)}\n"
            f"    {seq(rows)} {seq(scopes)}\n    {seq(observed)})")


def generate(provider_text, app_text, namespace="direct", *, transparent=False):
    provider = LocalProgram(provider_text, 'input')
    app = LocalProgram(app_text, 'app', [provider.summary()])
    origins = {}
    left = quote(provider, origins)
    right = quote(app, origins)
    # Only propose a parse. The witness must regenerate every source byte,
    # including the two unmatched arms of the final result test.
    values = re.findall(r'input::Input\.read\(\) => Some\(([0-9]+)\)', app_text)
    need(values and all(int(v) <= 255 for v in values), 'expected u8 handler literals')
    tree = f'(one {values[0]})'
    for v in values[1:]:
        tree = f'(around {v} {tree})'
    charged = 'true' if 'charges calls' in provider_text else 'false'
    modules = {name: (HERE / f'{name}.antt').read_text().replace('from direct.', f'from {namespace}.')
               for name in ('Grammar', 'Projection', 'StackSource')}
    modules['StackWitness'] = f'''from std.Bool use {charged}
from std.List use [], ◌∷◌
from std.Path use refl
from {namespace}.StackSource use Pair, derived, one, {"around, " if len(values) > 1 else ""}unit, site, scope

{"abbrev " if transparent else ""}pub checked : Pair
  {q(provider_text)}
  {q(app_text)}
  {q(provider.emit())}
  {q(app.emit())}
  {left}
  {right}
checked = derived {charged} {tree} refl
'''
    return modules


def write(root, modules):
    mounts = dict(std=str(ROOT / 'antt/lib'), native=str(ROOT / 'antt/lib/native'))
    (root / 'antt-project.json').write_text(json.dumps({
        'name': 'direct', 'mounts': mounts, 'native-extensions': ['nat', 'char', 'string']}))
    src = root / 'src'
    src.mkdir(exist_ok=True)
    for name, text in modules.items():
        (src / f'{name}.antt').write_text(text)
    (src / 'Lib.antt').write_text(''.join(f'pub mod {name}\n' for name in modules))


def elaborate(root, **kwargs):
    return subprocess.run([os.environ.get('ANTT', ROOT / 'build/antt'), 'check', '-j', '1', root / 'src'],
                          env=dict(os.environ, ANTT_CACHE_DIR=str(root / 'cache')), **kwargs)


def kernels(root, claims):
    checker = os.environ.get('ANTT_CORE', ROOT / 'build/cargo/release/antt-core')
    selected = [word for name in claims for word in ('--show', 'direct.' + name)]
    result = subprocess.run([checker, '--kernel', 'both', '--hashes', '--allow-native-ext',
                             'nat,char,string', *selected, root / 'cache'], check=True,
                            capture_output=True, text=True)
    lines = result.stdout.splitlines()
    need({'kernel: new', 'kernel: proved', 'passed'} <= set(lines)
         and sum(s.endswith('axioms: none') for s in lines) == len(claims)
         and not re.search('not checked: [1-9]', result.stdout), 'incomplete kernel pass')
    for line in lines:
        if line.startswith(('kernel:', 'checked:', '-- content hash of the statement of ',
                            '-- it rests on ', 'passed')):
            print(line)


def fixtures():
    examples = HERE.parent.parent / 'resumable'
    for name, provider, app in [
            ('Handled', examples / 'input.rt', examples / 'handled.rt'),
            ('Shadow', examples / 'input.rt', HERE / 'shadow.rt'),
            ('Counted', HERE / 'charged.rt', HERE / 'counted.rt')]:
        yield name, generate(provider.read_bytes().decode(), app.read_bytes().decode())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kernels', action='store_true')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        modules, claims = {}, ['StackSource.lexical', 'StackSource.charging']
        for name, project in fixtures():
            modules[name] = project.pop('StackWitness')
            modules.update(project)
            claims.append(name + '.checked')
        write(work, modules)
        elaborate(work, check=True)
        if args.kernels:
            kernels(work, claims)
