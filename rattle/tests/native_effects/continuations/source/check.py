#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check a direct frontend inventory against a concrete grammar in AnTT."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(ROOT / 'compiler/cli/scoped'))
import lower

Q = json.dumps


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def number(n):
    need(type(n) is int and n >= 0, 'expected a natural number')
    return str(n)


def seq(items):
    return '(' + ' ∷ '.join([*items, '[]']) + ')'


class Parse:
    """Propose an AST. The checked grammar must print the exact input bytes."""

    def __init__(self, text):
        self.text, self.pos = text, 0

    def eat(self, literal):
        if not self.text.startswith(literal, self.pos):
            return False
        self.pos += len(literal)
        return True

    def take(self, literal):
        need(self.eat(literal), f'expected {literal!r} at byte {self.pos}')

    def word(self):
        match = re.compile('[a-z]+').match(self.text, self.pos)
        need(match, f'expected a lowercase name at byte {self.pos}')
        self.pos = match.end()
        return match[0]

    def atom(self):
        if self.eat('('):
            inner = self.form()
            self.take(')')
            return f'(grouped {inner})'
        match = re.compile(r'(?:0|[1-9][0-9]{0,2})(?![0-9])').match(self.text, self.pos)
        need(match and int(match[0]) <= 255, f'expected a u8 literal at byte {self.pos}')
        self.pos = match.end()
        typed = 'true' if self.eat('u8') else 'false'
        return f'(numeral {match[0]} refl {typed})'

    def form(self):
        left = self.atom()
        for symbol, constructor in [(' + ', 'plus'), (' * ', 'times')]:
            if self.eat(symbol):
                return f'({constructor} {left} {self.atom()} refl)'
        return left

    def byte(self):
        return f'(numeric {self.form()} refl)'

    def expr(self):
        if self.eat('perform E'):
            x = f'(ask {Q(self.word())})'
            self.take('.read()')
        elif self.eat('get_'):
            x = f'(invoke {Q(self.word())})'
            self.take('()')
        elif self.eat('handle { '):
            body = self.expr()
            self.take(' } with { E')
            key = self.word()
            self.take(' => Fixed { value: ')
            x = f'(install {Q(key)} {self.byte()} {body})'
            self.take(' } }')
        else:
            x = f'(literal {self.byte()})'
        return f'(seq {x} {self.expr()})' if self.eat('; ') else x

    def program(self):
        keys, helpers = [], []
        while self.eat('effect E'):
            keys.append(self.word())
            self.take(' { fn read() -> u8; }\n')
        self.take('#[derive(Clone, Copy)]\nstruct Fixed { value: u8 }\n')
        for k in keys:
            self.take('handler E' + k + ' for Fixed { fn read(&self) -> u8 { self.value } }\n')
        while self.eat('fn get_'):
            name = self.word()
            self.take('() -> u8 { ')
            helpers.append(f'({Q(name)}, {self.expr()})')
            self.take(' }\n')
        self.take('fn main() -> u8 { ')
        body = self.expr()
        self.take(' }\n')
        need(self.pos == len(self.text), 'trailing text')
        return seq(map(Q, keys)), seq(helpers), body


def inventory(program):
    code = program.emit()
    rows, sites = [], []
    for fn in program.functions.values():
        need(all(re.fullmatch('E[a-z]+', k) and mut is False for k, mut in fn.row.items()),
             'expected shared effect row')
        rows.append((fn.name, sorted(fn.row)))
        for site in fn.sites:
            sites.append((fn.name, site.target, site.operation, site.node.start, site.args.end))
    return dict(text=program.source, code=code, rows=rows, sites=sites, routes=program.routes)


def render_route(route, code, *, parallel=False):
    bindings = []
    need(route['crate'] == 'app' and not route['callback'] and not route['mixed'], 'wrong site kind')
    for index, frame in enumerate(route['frames']):
        parameter = index == len(route['frames']) - 1
        need(parameter or parallel or len(frame) == 1, 'only single installations are supported')
        for key, alias, name in frame:
            need(alias is None, 'forwarding is outside this grammar')
            pos = 0 if parameter else code.index(f'let {name} = ') + len('let ')
            bindings.append(f'(bind {Q(key)} {Q(name)} {pos})')
    head = ' '.join(Q(route[k]) for k in ('function', 'target', 'method'))
    pos, order = number(route['offset']), number(route['call_order'])
    need(type(route['slot']) is int, 'expected a slot')
    slot = number(-route['slot'])
    used = f"(bind {Q(route['key'])} {Q(route['receiver'])} {number(route.get('binding_byte', 0))})"
    return f'(route {head} {pos} {order} {slot} {seq(bindings)} {used})'


def witness(ast, observed):
    ks, fs, e = ast
    rows = seq(f'({Q(f)}, {seq(Q(k[1:]) for k in row)})' for f, row in observed['rows'])
    sites = seq(f'(site {Q(f)} {Q(g)} {Q(m)} {number(a)} {number(b)})'
                for f, g, m, a, b in observed['sites'])
    routes = seq(render_route(route, observed['code']) for route in observed['routes'])
    return f'''from std.Bool use true, false
from std.Option use some
from std.List use [], ◌∷◌
from std.Path use refl
use direct.DirectRun as Run
from std.Path use ◌≡◌
from direct.Grammar use octet, numeric, numeral, grouped, plus, times, literal, ask, install, invoke, seq
from direct.Projection use Complete, derived, site, bind, route

abbrev pub checked : Complete
  {Q(observed['text'])}
  {Q(observed['code'])}
  {rows}
  {sites}
  {routes}
checked = derived {ks} {fs} {e} refl refl

pub calls : Run.trace checked false ≡ Run.trace checked true
calls = Run.same_trace checked

pub answered : Run.safe (Run.trace checked true) ≡ true
answered = Run.answered checked
'''


def project(root):
    mounts = dict(std=str(ROOT / 'antt/lib'), native=str(ROOT / 'antt/lib/native'),
                  text=str(ROOT / 'antt/lib/native-text'),
                  effects=str(HERE.parents[1] / 'semantics'))
    (root / 'antt-project.json').write_text(json.dumps({
        'name': 'direct', 'mounts': mounts, 'native-extensions': ['nat', 'char', 'string']}))
    src = root / 'src'
    src.mkdir(exist_ok=True)
    for name in ('Grammar.antt', 'Projection.antt', 'Rows.antt', 'DirectRun.antt', 'Service.antt'):
        shutil.copyfile(HERE / name, src / name)
    (src / 'Lib.antt').write_text('pub mod Grammar\npub mod Rows\npub mod Projection\npub mod DirectRun\npub mod Service\npub mod Witness\n')
    with (src / 'Lib.antt').open('a') as lib:
        for name in ('ScopedFold', 'OneShot', 'Ledger', 'DirectAction', 'DirectSteps', 'ActionMixed'):
            body = (HERE / (name + '.antt')).read_text()
            (src / (name + '.antt')).write_text(body.replace('Rattle.Continuations', 'effects.Continuations')
                                                .replace('Rattle.', 'direct.'))
            lib.write('pub mod ' + name + '\n')
    return src / 'Witness.antt'


def check_bundle(bundle, program, observed):
    # Connect to the direct CLI outputs without treating an existing
    # executable, its verdict or its provenance as a parser certificate.
    files = list((bundle / 'app/src').iterdir())
    need(len(files) == 1 and files[0].read_bytes() == observed['code'].encode('ascii'),
         'stale lowered source')
    for path, actual in [('app/effects.json', program.summary()), ('routes.json', observed['routes'])]:
        before = json.loads((bundle / path).read_bytes())
        need(json.dumps(before, sort_keys=True) == json.dumps(actual, sort_keys=True),
             f'stale {path}')


def run(root, source, kernels=False, bundle=None):
    ast = Parse(source).program()
    program = lower.Program(source)
    observed = inventory(program)
    if bundle:
        check_bundle(bundle, program, observed)
    target = project(root)
    target.write_text(witness(ast, observed))
    extended = source == (HERE / 'extended.rt').read_text()
    values = extended or any(source == (HERE / name).read_text() for name in ('values.rt', 'arithmetic.rt'))
    if values:
        expected = [('clock', 255), ('price', 41), ('clock', 0), ('price', 41),
                    ('clock', 0), ('price', 128), ('clock', 0), ('price', 41)]
        if extended:
            expected = [('clock', 0), ('price', 72)] * 2 + expected
        trace = seq(f'("{key}", some (octet {value} refl))' for key, value in expected)
        with target.open('a') as proof:
            proof.write(f"""
pub bytes : Run.trace checked true ≡ (some (octet 41 refl), {trace})
bytes = refl
""")
    shutil.copyfile(HERE / 'Example.antt', target.parent / 'Example.antt')
    with (target.parent / 'Lib.antt').open('a') as lib:
        lib.write('pub mod Example\n')
    cache = root / 'cache'
    cmd = [os.environ.get('ANTT', ROOT / 'build/antt'), 'check', '-j', '1', target.parent]
    env = dict(os.environ, ANTT_CACHE_DIR=str(cache))
    subprocess.run(cmd, check=True, env=env)
    if kernels:
        checker = os.environ.get('ANTT_CORE', ROOT / 'build/cargo/release/antt-core')
        names = ['direct.Rows.precise', 'direct.Projection.nearest', 'direct.Projection.every', 'direct.Projection.complete',
                 'direct.DirectRun.forwarded', 'direct.DirectRun.kept', 'direct.DirectRun.body',
                 'direct.DirectRun.bind_helper', 'direct.DirectRun.independent',
                 'direct.DirectRun.same_trace', 'direct.DirectRun.answered',
                 'direct.Witness.checked', 'direct.Witness.calls', 'direct.Witness.answered',
                 'direct.DirectAction.tree', 'direct.DirectAction.through',
                 'direct.DirectAction.paid', 'direct.DirectAction.settled', 'direct.DirectAction.checked',
                 'direct.DirectSteps.advance', 'direct.DirectSteps.split', 'direct.DirectSteps.finish',
                 'direct.DirectSteps.complete', 'direct.DirectSteps.progress', 'direct.DirectSteps.balance',
                 'direct.DirectSteps.checked', 'direct.DirectSteps.finished', 'direct.DirectSteps.recover',
                 'direct.ActionMixed.execute', 'direct.ActionMixed.interrupted', 'direct.DirectSteps.append',
                 'direct.ActionMixed.project', 'direct.ActionMixed.reflect', 'direct.ActionMixed.project_path',
                 'direct.ActionMixed.reflect_path', 'direct.ActionMixed.verified',
                 'direct.Service.outline', 'direct.Service.resolved', 'direct.Service.aligned',
                 'direct.Service.satisfies', 'direct.Service.resume']
        if values:
            names.append('direct.Witness.bytes')
        names.extend('direct.Example.' + key
                     for key in ('ready', 'budget', 'service', 'actual', 'cancel', 'dispatch', 'actions', 'charged', 'action_contract', 'polled', 'abandoned', 'recover', 'resume_cut'))
        selected = [word for name in names for word in ('--show', name)]
        result = subprocess.run([checker, '--kernel', 'both', '--hashes', '--allow-native-ext',
                                 'nat,char,string', *selected, cache], check=True,
                                capture_output=True, text=True)
        lines = result.stdout.splitlines()
        need({'kernel: new', 'kernel: proved', 'passed'} <= set(lines)
             and sum(s.endswith('axioms: none') for s in lines) == len(names)
             and not re.search('not checked: [1-9]', result.stdout), 'incomplete kernel pass')
        for line in lines:
            if line.startswith(('kernel:', 'checked:', '-- content hash of the statement of ',
                                '-- it rests on ', 'passed')):
                print(line)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, nargs='?', default=HERE / 'nested.rt')
    parser.add_argument('--kernels', action='store_true')
    parser.add_argument('--bundle', type=Path, help='compare direct scoped output for crate app')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        run(Path(directory), args.source.read_bytes().decode('ascii'), args.kernels, args.bundle)
