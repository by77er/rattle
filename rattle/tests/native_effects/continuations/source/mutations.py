#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Change individual projections, keeping the rest of the input fixed."""
from copy import deepcopy
import os
from pathlib import Path
import subprocess
import tempfile

import check


def variants(original):
    data = deepcopy(original)
    data['text'] = data['text'].replace('get_zero();', 'get_zero(); get_zero();')
    yield 'extra source call', data

    data = deepcopy(original)
    data['code'] = data['code'].replace('value: 1', 'value: 0', 1)
    yield 'wrong handler initializer', data

    data = deepcopy(original)
    data['sites'] = [s for s in data['sites'] if s[1] != 'get_zero']
    yield 'omitted pure call', data

    data = deepcopy(original)
    data['sites'].append(data['sites'][-1])
    yield 'invented helper call', data

    data = deepcopy(original)
    data['rows'] = [(f, ['Eclock'] if f == 'get_quote' else keys) for f, keys in data['rows']]
    yield 'lost propagated row member', data

    data = deepcopy(original)
    data['routes'].pop(0)
    yield 'missing operation receiver', data

    data = deepcopy(original)
    for r in data['routes']:
        if r['target'] == 'get_sample':
            r['target'] = r['method'] = 'get_quote'
    yield 'same-row helper swap', data

    data = deepcopy(original)
    data['routes'][-1]['offset'] += 1
    yield 'shifted offset', data

    data = deepcopy(original)
    data['routes'][-1]['slot'] = -2
    yield 'wrong helper argument', data

    data = deepcopy(original)
    inner = next(r for r in data['routes'] if r['receiver'] == 'rattle_scope_4')
    outer = next(r for r in data['routes'] if r['receiver'] == 'rattle_scope_3')
    inner.update(receiver=outer['receiver'], binding_byte=outer['binding_byte'])
    yield 'bypassed shadow', data

    data = deepcopy(original)
    data['routes'][-1]['binding_byte'] += 1
    yield 'wrong installation byte', data


def exercise(root):
    source = (check.HERE / 'nested.rt').read_bytes().decode('ascii')
    check.run(root, source)
    observed = check.inventory(check.lower.Program(source))
    ast = check.Parse(source).program()
    src = root / 'src'
    for name, data in variants(observed):
        check.need(data != observed, f'stale edit {name}')
        (src / 'Witness.antt').write_text(check.witness(ast, data))
        result = subprocess.run([os.environ.get('ANTT', check.ROOT / 'build/antt'), 'check',
                                 '-j', '1', src], capture_output=True, text=True,
                                env=dict(os.environ, ANTT_CACHE_DIR=str(root / 'cache')))
        log = result.stdout + result.stderr
        check.need(result.returncode and 'TypeMismatch: in `checked`' in log,
                   f'expected a certificate mismatch for {name}\n{log[:1200]}')
        print('rejected', name)
    # The discarded clock replies and the shadowed price are observable
    # even though main returns zero in every altered claim.
    expected = [('clock', True), ('price', False), ('clock', False), ('price', False),
                ('clock', False), ('price', True), ('clock', False), ('price', False)]
    for label, events in [
            ('baseline', expected),
            ('missing clock', expected[1:]),
            ('escaped shadow', expected[:-1] + [('price', True)]),
            ('reordered operations', [expected[1], expected[0], *expected[2:]]),
            ('duplicate price', expected + [expected[-1]])]:
        values = check.seq(f'("{k}", some {str(v).lower()})' for k, v in events)
        claim = f"""
pub trace : Run.interpret checked true ≡ (some false, {values})
trace = refl
"""
        (src / 'Witness.antt').write_text('from std.Option use some\n' +
                                           check.witness(ast, observed) + claim)
        result = subprocess.run([os.environ.get('ANTT', check.ROOT / 'build/antt'), 'check',
                                 '-j', '1', src], capture_output=True, text=True,
                                env=dict(os.environ, ANTT_CACHE_DIR=str(root / 'cache')))
        log = result.stdout + result.stderr
        if label == 'baseline':
            check.need(result.returncode == 0, f'expected eight replies\n{log[:1200]}')
            print('accepted eight replies and result zero')
        else:
            check.need(result.returncode and 'TypeMismatch: in `trace`' in log,
                       f'expected a trace mismatch for {label}\n{log[:1200]}')
            print('rejected', label)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as directory:
        exercise(Path(directory))
