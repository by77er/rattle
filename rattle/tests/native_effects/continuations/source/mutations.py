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

    def elaborate():
        result = subprocess.run([os.environ.get('ANTT', check.ROOT / 'build/antt'), 'check',
                                 '-j', '1', src], capture_output=True, text=True,
                                env=dict(os.environ, ANTT_CACHE_DIR=str(root / 'cache')))
        log = result.stdout + result.stderr
        return result, log

    action = src / 'DirectAction.antt'
    original = action.read_text()
    for label, before, after in [
            ('drop mutation', 'E.mutation w.0 r.1 ∷ ', ''),
            ('stale receiver', '(inl r.0, (r.1,', '(inl r.0, (w.0,'),
            ('duplicate direct reply', 'E.mutation w.0 r.1 ∷ E.reply (inl i) r.0 ∷ xs',
             'E.mutation w.0 r.1 ∷ E.reply (inl i) r.0 ∷ E.reply (inl i) r.0 ∷ xs'),
            ('lose caller history', 'λ xs. w.1 (E.mutation', 'λ xs. (E.mutation')]:
        check.need(original.count(before) == 1, f'stale edit {label}')
        action.write_text(original.replace(before, after))
        result, log = elaborate()
        check.need(result.returncode and 'in `tree`' in log,
                   f'expected action correspondence failure for {label}\n{log[:1200]}')
        print('rejected', label)
        action.write_text(original)

    steps = src / 'DirectSteps.antt'
    original = steps.read_text()
    for label, before, after, claim in [
            ('restore stale method state', '(changed i k (step i s).0 (step i s).1)',
             '(changed i k (step i s).0 s)', 'advance'),
            ('publish again instead of replying', '(E.reply (inl i) r) (ready',
             '(E.publish (inl i)) (ready', 'advance'),
            ('clear outstanding before reply', 'outstanding (changed i _ _ _) = fee i.0',
             'outstanding (changed i _ _ _) = 0', 'balance')]:
        check.need(original.count(before) == 1, f'stale edit {label}')
        steps.write_text(original.replace(before, after))
        result, log = elaborate()
        check.need(result.returncode and f'in `{claim}`' in log,
                   f'expected method step failure for {label}\n{log[:1200]}')
        print('rejected', label)
        steps.write_text(original)

    mixed = src / 'ActionMixed.antt'
    original = mixed.read_text()
    for label, before, after in [
            ('charge a poll', 'b (parked q gs k) s n b', 'b (parked q gs k) s n (b + 1)'),
            ('lose disposal charge', '(b + (drop g s).1)', 'b'),
            ('reuse pre-dispatch state', '(running (k r)) t (n + reserve q) (b + cost (log', '(running (k r)) s (n + reserve q) (b + cost (log'),
            ('erase dispatch cost', '(b + cost (log []))', 'b')]:
        check.need(original.count(before) == 1, f'stale edit {label}')
        mixed.write_text(original.replace(before, after))
        result, log = elaborate()
        check.need(result.returncode and 'in `project`' in log,
                   f'expected mixed projection failure for {label}\n{log[:1200]}')
        print('rejected', label)
        mixed.write_text(original)

    for label, before, after in [
            ('charge twice after a pause', 'b + cost xs + DS.future', 'b + cost xs + cost xs + DS.future'),
            ('forget reservation on resume', 'end out.1 (n + reserve q) ×', 'end out.1 n ×')]:
        check.need(original.count(before) == 1, f'stale edit {label}')
        mixed.write_text(original.replace(before, after))
        result, log = elaborate()
        check.need(result.returncode and 'in `interrupted`' in log,
                   f'expected interrupted dispatch failure for {label}\n{log[-1600:]}')
        print('rejected', label)
        mixed.write_text(original)

    # Even a dishonest reader cannot forge a u8 or silently truncate
    # a receiver whose reply the program later discards.
    wide = (check.HERE / 'values.rt').read_text()
    wide_data = check.inventory(check.lower.Program(wide))
    valid = check.witness(check.Parse(wide).program(), wide_data)
    for label, before, after, claim in [
            ('out of range byte', 'numeral 255 refl', 'numeral 256 refl', 'checked'),
            ('truncate ignored reply', 'value: 128', 'value: 127', 'checked'),
            ('alter discarded literal', 'u8 { 2 }', 'u8 { 3 }', 'checked')]:
        check.need(before in valid, f'stale edit {label}')
        (src / 'Witness.antt').write_text(valid.replace(before, after, 1))
        result, log = elaborate()
        check.need(result.returncode and f'in `{claim}`' in log,
                   f'expected a byte witness failure for {label}\n{log[-1500:]}')
        print('rejected', label)

    # Both source and emitted text agree on the invalid arithmetic.
    # The result of the last expression is zero, but its operand overflows.
    for expr in ['255u8 + 1u8', '128u8 * 2u8', '(255u8 + 1u8) * 0u8']:
        overflow = wide.replace('u8 { 2 }', 'u8 { ' + expr + ' }')
        candidate = check.witness(check.Parse(overflow).program(),
                                  check.inventory(check.lower.Program(overflow)))
        (src / 'Witness.antt').write_text(candidate)
        result, log = elaborate()
        check.need(result.returncode and 'in `checked`' in log and 'expected type `leb (' in log,
                   f'expected a range failure for {expr}\n{log[-1500:]}')
        print('rejected overflow', expr)

    for name, data in variants(observed):
        check.need(data != observed, f'stale edit {name}')
        (src / 'Witness.antt').write_text(check.witness(ast, data))
        result, log = elaborate()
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
        values = check.seq(f'("{k}", some (octet {int(v)} refl))' for k, v in events)
        claim = f"""
pub trace : Run.trace checked true ≡ (some (octet 0 refl), {values})
trace = refl
"""
        (src / 'Witness.antt').write_text(check.witness(ast, observed) + claim)
        result, log = elaborate()
        if label == 'baseline':
            check.need(result.returncode == 0, f'expected eight replies\n{log[:1200]}')
            print('accepted eight replies and result zero')
        else:
            check.need(result.returncode and 'TypeMismatch: in `trace`' in log,
                       f'expected a trace mismatch for {label}\n{log[:1200]}')
            print('rejected', label)


    (src / 'Witness.antt').write_text(check.witness(ast, observed))
    example = src / 'Example.antt'
    example.write_text('from std.Option use some\nfrom direct.Grammar use octet\n' + example.read_text())
    with (src / 'Example.antt').open('a') as proof:
        proof.write("""
pub undercharge : (summary (P.lower price (λ _. 1) (plan (source checked)))).0 ≡ 7
undercharge = refl

pub skipped : move held 0 8 (S.dropping []) 0 8
skipped = S.cancel request [ true ] done 0 8

pub unpaid : move (S.dropping [ true ]) 0 8 (S.dropping []) 1 8
unpaid = S.release true [] 0 8

pub lost_state : stateful step tree 0 ≡ (some (octet 0 refl), 0)
lost_state = refl

pub lost_read : delivered (some (octet 0 refl)) 7
lost_read = (dispatch.0, dispatch.1)

pub wrong_reply : delivered (some (octet 1 refl)) 8
wrong_reply = (dispatch.0, dispatch.1)
""")
    result, log = elaborate()
    for name in ('undercharge', 'skipped', 'unpaid', 'lost_state', 'lost_read', 'wrong_reply'):
        check.need(result.returncode and f'TypeMismatch: in `{name}`' in log,
                   f'expected a mixed proof failure for {name}\n{log}')
        print('rejected', name)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as directory:
        exercise(Path(directory))
