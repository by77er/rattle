#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Quantify over the allocator choices of the direct arithmetic reader."""
import argparse
from pathlib import Path
import re
import direct_link as direct
from direct_link import HERE, need, placement


def replay_tree():
    # A call has (child, sibling). Calls into the two handler methods
    # have no subcalls. Every invocation and result is checked by replay.
    def call(body='tt', rest='tt'):
        return f'((refl, refl, refl), (refl, refl, refl), {body}, {rest})'

    def quote(rest='tt'):
        return call(call(rest=call(call())), rest)

    sample = call(quote(quote()), quote(quote()))
    return call(call(rest=sample))


def stage(work, bundle):
    src = direct.companion(work, bundle, HERE / 'arithmetic.rt', recorded=True)
    with (src / 'Lib.antt').open('a') as lib:
        for name in ('Flexible', 'Choices', 'Limit', 'Legal', 'Rebase', 'Space', 'ByteSlot', 'NestedWorld', 'ChargedWorld', 'Slots'):
            text = (HERE / (name + '.antt')).read_text()
            (src / (name + '.antt')).write_text(text.replace('Rattle.', 'TreeBudget.'))
            lib.write(f'pub mod {name}\n')
    path = src / 'Coverage.antt'
    head, body = (HERE / 'ArithmeticTape.antt.in').read_text().split('-- BEGIN arithmetic')
    path.write_text(head + path.read_text() + '\n' + body.replace('__TREE__', replay_tree()))
    return src


def reject(work, src, bundle):
    path = src / 'Coverage.antt'
    original = path.read_text()
    # Reuse of a dead address succeeds in the positive witness. These
    # controls overlap live storage or start below the allowed range.
    reuse = original[original.index('pub reuse :'):]
    invalid = ''.join(reuse.replace('reuse', name).replace('Valid 4096 1 2 2', 'Valid 4096 ' + slots)
                      for name, slots in [('null_start', '0 2 2'), ('over_static', '4096 2 2'),
                                          ('over_price', '1 1 2'), ('early_reuse', '1 2 1')])
    for label, slots in [('zero_static', '0 1 2 2'), ('moved_overlap', '8192 8192 2 2')]:
        invalid += reuse.replace('reuse', label).replace('Valid 4096 1 2 2', 'Valid ' + slots)
    try:
        path.write_text(original + invalid + """
pub wrong_access : W.accesses (log_at 4096 1 2 2) ≡ ops 4096 1 2 3
wrong_access = refl
pub short_meter : Meter.charge cost (F.visible (log_at 4096 1 2 2)) ≡ 7
short_meter = refl
pub no_replies : Protocol.scan ReadEvent entering (λ _ _. []) [] (F.visible (log_at 4096 1 2 2)) ≡ expected_reads
no_replies = refl
""")
        result = placement.verdict(work, src, 'wrong', [bundle / 'app/app.theorem'])
        need(result.returncode and not (work / 'wrong').exists()
             and result.stdout.count('error:') == 9
             and result.stdout.count('expected type') == 9
             and not any(i in result.stdout for i in ('not in scope', 'broke off', "can't infer", 'Parse:')),
             result.stdout)
    finally:
        path.write_text(original)
    print('PASS rejected both nulls, both static overlaps, both live overlaps, wrong address, undercharge and omitted replies')


def kernels(work, src, bundle):
    # Public record fields belong to their records, outside the namespace
    # of the top-level and parameterized theorems requested below.
    source = (src / 'Coverage.antt').read_text()
    declarations = re.sub(r'^ *pub record .*\n(?: +.*\n)+', '', source, flags=re.M)
    goals = re.findall(r'^ *(?:unfoldable )?pub (\w+) :', declarations, re.M)
    need({'found', 'valid', 'recorded', 'same_run', 'motions', 'relocated', 'replayed', 'physical_at',
          'retired', 'visible_at', 'fee_at', 'schedule', 'certified', 'uniform', 'safety', 'released',
          'trace_prefix', 'every_return', 'any_delivery', 'any_cursor', 'reuse', 'shifted', 'all_starts', 'placed_ok', 'locate'} <= set(goals),
         'missing arithmetic proof goal')
    placement.kernels(work, goals=(), coverage_goals=goals, caches=[bundle / 'app/app.theorem.cache'],
                      extra_goals=['TreeBudget.' + name for name in (
                          'ByteSlot.choose', 'ByteSlot.loaded', 'ByteSlot.repack', 'Flexible.replay',
                          'ReplayTape.realize', 'Rebase.conclude')])


def run(work, bundle, *, mutations=False, replay=False):
    src = stage(work, bundle)
    result = placement.verdict(work, src, 'checked', [bundle / 'app/app.theorem'])
    need(result.returncode == 0 and direct.AUDIT in result.stdout.splitlines()
         and not (work / 'checked.axioms').exists(), result.stdout)
    need((work / 'checked').read_bytes() == (bundle / 'checked/app').read_bytes(),
         'supplementary proof changed executable')
    print('PASS direct arithmetic linked schedule, unchanged executable', flush=True)
    if replay:
        kernels(work, src, bundle)
    if mutations:
        reject(work, src, bundle)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bundle', type=Path)
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--kernels', action='store_true')
    parser.add_argument('--mutations', action='store_true')
    args = parser.parse_args()
    run(args.work, args.bundle, mutations=args.mutations, replay=args.kernels)
