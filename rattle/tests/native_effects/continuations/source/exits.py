#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Check typed return and cancel arms of a local cross-crate reader."""
from pathlib import Path
import re
import tempfile

from stack import CALL, HERE, LocalProgram, collect, elaborate, kernels, need, q, quote, write

HEADER = re.compile(r'input::Input\.read\(\) => (?:Some\(([0-9]+)\)|None), return n'
                    r'(?: => n(?:\.saturating_add\(([0-9]+)\))?, cancel => ([0-9]+)|: u16 -> bool => n == ([0-9]+), cancel => (true|false)),')


def byte(value):
    need(int(value) <= 255, 'expected a byte')
    return f'(octet {int(value)} refl)'


def generate(provider_text, app_text):
    dep = LocalProgram(provider_text, 'input')
    app = LocalProgram(app_text, 'app', [dep.summary()])
    origins = {}
    source = quote(dep, origins)
    data = collect(app.suspended, origins)
    (owner, fn), = data['functions'].items()
    need(owner == 'main' and not fn['elided'] and not fn['plan']['sites'], 'expected one main')
    scope, = fn['plan']['scopes']
    arm, = scope['arms']
    site, = scope['inside']['sites']
    key, = site['keys']
    need(site['kind'] == 'call' and not scope['inside']['scopes'], 'expected one call')
    need(not (scope['awaits'] or arm['forward'] or arm['mandatory'] or site['boxed']), 'unsupported scope')
    need(not fn['plan']['row'] and scope['inside']['row'] == [key], 'unexpected scope row')
    need(set(scope['exits']) == {'return', 'cancel'}, 'need both exits')
    match = HEADER.search(app_text)
    need(match, 'expected a supported exit expression')
    value, add, fallback, test, denied = match.groups()
    choice = f'(some {byte(value)})' if value else 'none'
    tree = f'(keep {byte(fallback)})' if fallback else f'(compare {byte(test)} {denied})'
    if add:
        tree = f'(increment {byte(add)} {byte(fallback)})'
    code = app.emit().encode()
    call, = CALL.finditer(code)
    op, = data['operations'].values()
    target = f'''(unit {q(op['operation'])} {q(op['payload'])} {q(op['reply'])} {q(op['counter'] or '')}
        [ ("main", []) ]
        [ scope 1 {scope['byte_start']} {scope['byte_end']} {q(arm['key'])} [ {q(key)} ] ]
        [ site "main" {q(site['target'])} {q(key)} {q(call[2].decode())} [ 1 ]
          {site['byte_start']} {site['byte_end']} {call.start()} {call.end()} 0 ])'''
    ranges = re.search(rb'= rattle_scope_value; (.*?) }, ::core::result::Result::Err\(\(\)\) => { (.*?) } };', code)
    need(ranges, 'missing translated exit arms')

    def extent(name, group):
        arm = scope['exits'][name]
        need(not any(arm['plan'].values()), 'exit needs its own transfer')
        return (f"clause {q(name)} {q(arm['result_type'])} {q(arm['answer_type'])} "
                f"{arm['byte_start']} {arm['byte_end']} {ranges.start(group)} {ranges.end(group)}")

    bool_import = f'from std.Bool use {denied}\n' if denied else ''
    return f'''{bool_import}from std.List use [], ◌∷◌
from std.Option use {"some" if value else "none"}
from std.Path use refl, ◌≡◌
use direct.ExitRun as X
use direct.Continuations as C
use direct.SourceRun as R
from direct.Grammar use octet
from direct.StackSource use unit, site, scope
from direct.ExitSource use Pair, derived, {"increment" if add else "keep" if fallback else "compare"}, clause

abbrev pub checked : Pair
    {q(provider_text)}
    {q(app_text)}
    {q(dep.emit())}
    {q(app.emit())}
    {source}
    {target}
    ({extent('return', 1)}, {extent('cancel', 2)})
checked = derived {choice} {tree}
'''


def fixtures():
    path = HERE.parents[1] / 'resumable'
    provider = (path / 'input.rt').read_text()
    template = (path / 'handled.rt').read_text()
    for name, expression, expected in [
            ('Kept', 'Some(41), return n => n, cancel => 0', '42'),
            ('Increment', 'Some(41), return n => n.saturating_add(1), cancel => 0', '43'),
            ('Refused', 'None, return n => n, cancel => 42', '42'),
            ('Predicate', 'Some(255), return n: u16 -> bool => n == 42, cancel => false', 'true'),
            ('Recovered', 'None, return n: u16 -> bool => n == 42, cancel => true', 'true')]:
        app = template.replace('=> Some(41),', '=> ' + expression + ',').replace('Some(42)', expected)
        yield name, provider, app


def stage(work):
    modules = {name: (HERE / (name + '.antt')).read_text()
               for name in ('Grammar', 'Projection', 'StackSource', 'ExitSource')}
    for name, path in [('Continuations', HERE.parents[1] / 'semantics/src/Continuations.antt'),
                       ('SourceRun', HERE.parent / 'local/SourceRun.antt'),
                       *[(n, HERE / (n + '.antt')) for n in ('ScopedFold', 'OneShot', 'ExitRun')]]:
        modules[name] = path.read_text().replace('Rattle.', 'direct.')
    for name, provider, app in fixtures():
        status, event = EXPECTED[name]
        modules[name] = generate(provider, app) + f"""
pub observed : X.returns checked ≡ ({status}, [ C.publish R.read, {event} ])
observed = refl
"""
    write(work, modules)
    return modules


EXPECTED = {
    'Increment': (0, 'C.reply R.read 41'),
    'Kept': (0, 'C.reply R.read 41'),
    'Refused': (0, 'C.canceled R.read'),
    'Predicate': (1, 'C.reply R.read 255'),
    'Recovered': (0, 'C.canceled R.read'),
}


def run(work):
    import sys
    sys.path.insert(0, str(HERE / 'coverage'))
    from inventory import driver
    for name, provider, app in fixtures():
        files = [work / 'input.rt', work / 'app.rt']
        files[0].write_text(provider)
        files[1].write_text(app)
        driver(work, name, 'L', files)
        print('MIR accepted', name)
    modules = stage(work)
    elaborate(work, check=True)
    for name, old, new in [
            ('Kept', 'read() as u16 + 1', 'read() as u16 + 2'),
            ('Kept', 'return n => n', 'return n => 0'),
            ('Kept', '? as u16 + 1', '? as u16 + 2'),
            ('Kept', 'input::parse(rattle_scope_site1_ref)', 'input::parse(rattle_scope_site2_ref)'),
            ('Kept', 'let n = rattle_scope_value; n', 'let n = rattle_scope_value; 0'),
            ('Increment', 'rattle_scope_value; n.saturating_add(1)', 'rattle_scope_value; n.saturating_add(2)'),
            ('Refused', 'Err(()) => { 42 }', 'Err(()) => { 0 }'),
            ('Predicate', 'let rattle_scope_answer: bool', 'let rattle_scope_answer: u16'),
            ('Predicate', 'clause "return" "u16" "bool"', 'clause "return" "" "bool"'),
            ('Kept', 'clause "cancel" "" "" 173', 'clause "cancel" "" "" 174'),
            ('Recovered', 'Option<u8> { None }', 'Option<u8> { Some(41) }'),
            ('Recovered', 'C.canceled R.read', 'C.reply R.read 0'),
            ('Predicate', '(1, [ C.publish', '(0, [ C.publish')]:
        need(modules[name].count(old) == 1, old)
        path = work / 'src' / (name + '.antt')
        try:
            path.write_text(modules[name].replace(old, new))
            result = elaborate(work, capture_output=True, text=True)
            claim = 'observed' if 'R.read' in old or 'C.publish' in old else 'checked'
            need(result.returncode and f"TypeMismatch: in `{claim}`" in (result.stdout + result.stderr),
                 (old, result.stdout[-500:], result.stderr[-500:]))
            print('Rejected', name, old, '->', new)
        finally:
            path.write_text(modules[name])
    elaborate(work, check=True)
    kernels(work, ['ExitRun.' + n for n in ('fits', 'incremented', 'agreement', 'exact', 'charged', 'checked')]
            + [name + '.' + claim for name in EXPECTED for claim in ('checked', 'observed')])


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as temp:
        run(Path(temp))
