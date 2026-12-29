#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Read the launch and poll trees and verify the exact partial.rt input."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

from exercise import HERE, ROOT, SOURCE, collect, render
from check import project
from quote.render import bodies, quote


def scheduler(source, *, include_driver=False):
    rows = list(bodies(collect(source, stack=True), header='stack'))
    out = []
    targets = ['12930405624297993497', '18400609334029284859',
               '521110214662392824', '8952101719042709381']
    if include_driver:
        targets.extend(['6996351594143522028', '17206952677255285355'])
    for key in targets:
        [body] = [r for r in rows if r['stack'][0][0] == key]
        out.append(quote(body))
    return ''.join(out)


def literal(data):
    return ('from Prim.Native.String use String\nabbrev pub bytes : String\nbytes = '
            + json.dumps(data.decode('ascii')) + '\n')


def attach(src, original):
    (src/'InputFile.antt').write_text(literal(original))
    with (src/'Lib.antt').open('a') as lib:
        lib.write('pub mod InputFile\n')


def check(work):
    src = project(work)
    original = SOURCE.read_bytes()
    parsed = 'use Rattle.body.specs.Lowering as L\n' + render(collect(SOURCE)) + scheduler(SOURCE, include_driver=True)
    unit = src/'Source.antt'
    unit.write_text(parsed)
    attach(src, original)
    with (src/'Lib.antt').open('a') as lib:
        lib.write('pub mod Source\n')
        for name in ('Continuations', 'C1Release', 'InputSchedule', 'InputGrammar', 'InputBindings'):
            folder = HERE.parents[2]/'semantics/src' if name == 'Continuations' else HERE.parent/'poll'
            code = (folder/(name+'.antt')).read_text()
            (src/(name+'.antt')).write_text(code.replace('TreeBudget.Codes', 'RattleLemmas.Text').replace('TreeBudget.', 'Rattle.'))
            lib.write(f'pub mod {name}\n')

    def run(label, reject=None):
        result = subprocess.run([os.environ.get('ANTT', ROOT/'build/antt'), 'check', '-j', '1', src],
                                env=dict(os.environ, ANTT_CACHE_DIR=str(work/'cache')),
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if reject is None:
            result.check_returncode()
            print('PASS', label)
        elif result.returncode and f'TypeMismatch: in `{reject}`' in result.stdout:
            print('rejected', label)
        else:
            raise ValueError(f'unexpected check for {label}\n' + result.stdout[-4000:])

    run('source roundtrip, schedule, fees and typed call arguments')
    text = src/'InputFile.antt'
    for label, a, b in (
        ('ready on entry', 'YieldOnce(false)', 'YieldOnce(true)'),
        ('never mark ready', 'self.0 = true;', 'self.0 = false;'),
        ('omit wake', 'context.waker().wake_by_ref();', ''),
        ('skip poll budget', 'polls -= 1;', 'polls -= 2;'),
        ('reverse optional guard', 'if install {', 'if !install {'),
        ('release second field', 'release(pair.0', 'release(pair.1'),
        ('change digit', 'digit: 4', 'digit: 5'),
        ('duplicate request', 'release(last,', 'release(pair.1, &mut scratch).await; release(last,'),
        ('omit scratch increment', 'scratch.saturating_add(1)', 'scratch.saturating_add(0)'),
        ('earlier cancellation', 'run(false, 2)', 'run(false, 1)'),
        ('stale expected result', 'Some(2), 142, 142', 'Some(2), 142, 143'),
        ('unrecognized function', 'fn main() -> u8 {', 'fn extra() {}\nfn main() -> u8 {'),
    ):
        if original.count(a.encode()) != 1:
            raise ValueError('stale source control ' + label)
        text.write_text(literal(original.replace(a.encode(), b.encode())))
        run(label, 'exact')
    text.write_text(literal(original))
    for label, a, b in (
        ('typed child initial bit', 'S.construct 0 ((S.constant 11 0)', 'S.construct 0 ((S.constant 11 1)'),
        ('typed yield update', '(S.constant 7 1))', '(S.constant 7 0))'),
        ('typed run budget', '(S.constant 4 1) ∷ (S.constant 0 2)', '(S.constant 4 1) ∷ (S.constant 0 1)'),
    ):
        if parsed.count(a) != 1:
            raise ValueError('stale tree control ' + label)
        unit.write_text(parsed.replace(a, b))
        run(label, 'shape')
    for label, goal, a, b in (
        ('misplaced live guard', 'parent_body', 'start = 1044;', 'start = 1045;'),
        ('lost kept guard', 'parent_body', '1 ∷ 3 ∷ 5 ∷ 6 ∷ 12 ∷ []', '1 ∷ 3 ∷ 5 ∷ 12 ∷ []'),
        ('wrong pending child', 'parent_body', 'S.drop (S.variable 19) 8', 'S.drop (S.variable 12) 8'),
        ('cleanup at another await', 'parent_body',
         'start = 1186; length = 33; name = "" }) (S.drop (S.variable 6)',
         'start = 1106; length = 35; name = "" }) (S.drop (S.variable 6)'),
        ('child drop witness', 'child_body', 'S.drop (S.variable 2) 6', 'S.drop (S.variable 2) 5'),
        ('unpolled parent receiver', 'frame', 'S.drop (S.variable 21) 10', 'S.drop (S.variable 3) 10'),
        ('wrong poll witness', 'driver', 'S.method 1 5828525242193335279', 'S.method 2 5828525242193335279'),
        ('wrong digit base', 'destructor', 'S.constant 1 10)', 'S.constant 1 11)'),
        ('lost wake call position', 'yielding', 'start = 592; length = 15; name = "" }) (S.call 5',
         'start = 593; length = 15; name = "" }) (S.call 5'),
        ('wrong run log read position', 'run',
         'start = 1943; length = 9; name = "" }) (S.call 18',
         'start = 1661; length = 9; name = "" }) (S.call 18'),
        ('main call at earlier launch', 'main',
         'start = 2433; length = 12; name = "" }) (S.call 46',
         'start = 2048; length = 12; name = "" }) (S.call 46'),
    ):
        if parsed.count(a) != 1:
            raise ValueError('stale binding control ' + label)
        unit.write_text(parsed.replace(a, b))
        run(label, goal)
    unit.write_text(parsed)
    run('restored original')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as directory:
        check(Path(directory))
