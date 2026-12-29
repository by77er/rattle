#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Reject stale checker facts in the theorem of the original partial.rt."""
import argparse
from pathlib import Path
import re
import subprocess
import tempfile

from linked import HEADERS, HERE, ROOT, SOURCE, theorem_modules
from placement import replay_statements


def check(work, kernels=False):
    files, goals = theorem_modules(work, True)
    control = HERE / 'Derivation.antt'
    text = control.read_text()
    local = work / control.name
    files[files.index(f'Derivation.antt={control}')] = f'Derivation.antt={local}'
    for module in ('TransferRules.antt', 'ParkedCopies.antt', 'EntryRules.antt', 'ReleaseRules.antt'):
        source = HERE / module
        scratch = work / module
        scratch.write_text(source.read_text())
        files[files.index(f'{module}={source}')] = f'{module}={scratch}'
    logic = (ROOT / 'compiler/cli/requests/tests/logic.args').read_text().splitlines()

    def theorem(body):
        local.write_text(body)
        return subprocess.run(
            ['build/effects', 'theorem', *HEADERS, '--untracked', *logic,
             '--contracts', 'bazel-bin/library/core/core.contracts', *files,
             '--output', work / 'app.theorem', SOURCE],
            cwd=ROOT, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        )

    good = theorem(text)
    if good.returncode:
        raise ValueError(good.stdout)
    print('PASS actual checker derivations')
    if kernels:
        # These modules live in the checker project. Rechecking them
        # needs neither the linked verdict nor the Linux backend.
        replay_statements(goals, [
            ROOT / 'bazel-bin/bazel/checked_logic',
            ROOT / 'bazel-bin/library/core/core.contracts.cache',
            work / 'app.theorem.cache',
        ])
    # Each change demands a different result from the same checker.
    # Mutating independent equalities together also tests that each
    # failure points to its own equation, not a downstream use of it.
    expected = {}
    for name, old, new in (
        ('scratch', 'lent_to 3', 'lent_to 2'),
        ('pair', 'repeated (a_case [] (on_field 0 0', 'repeated (a_case [] (on_field 0 1'),
        ('extra', 'a_tie 24', 'a_tie 23'),
        ('slots', 'pointing 21 7', 'pointing 21 6'),
        ('guard', 'flag_tested 8 24', 'flag_tested 8 23'),
        ('owner', 'slot_use d.tables 5 ≡ a_flag 8', 'slot_use d.tables 5 ≡ a_flag 7'),
    ):
        if text.count(old) != 1:
            raise ValueError(f'stale mutation for {name}')
        text = text.replace(old, new)
        expected[name] = next(i for i, line in enumerate(text.splitlines(), 1)
                              if line.startswith(f'{name} = '))
    bad = theorem(text)
    if bad.returncode != 1 or any(
            f'Derivation.antt:{line}:' not in bad.stdout or f'{name} = ' not in bad.stdout
            for name, line in expected.items()):
        raise ValueError('unexpected mutation result\n' + bad.stdout[:4000])
    print('PASS rejected', ', '.join(expected))

    # Change independent theorem conclusions. Require a diagnostic in
    # each proof's body. Rejection in a dependent application won't do.
    def reject(module, faults):
        source = HERE / f'{module}.antt'
        original = source.read_text()
        rules = work / source.name
        ranges = {}
        for name, (old, new) in faults.items():
            begin = original.index(f'pub {name} ')
            # Two slot proofs can have identical prefixes. Restrict the
            # mutation to its declaration, including the proof body.
            following = re.search(r'^ *pub ', original[begin + 1:], re.MULTILINE)
            end = begin + 1 + following.start() if following else len(original)
            declaration = original[begin:end]
            if declaration.count(old) != 1:
                raise ValueError(f'stale mutation for {name}')
            original = original[:begin] + declaration.replace(old, new) + original[end:]
            lines = original.splitlines()
            start = next(i for i, line in enumerate(lines, 1) if line.lstrip().startswith(name + ' '))
            stop = next((i for i, line in enumerate(lines, 1)
                         if i > start and line.lstrip().startswith('pub ')), len(lines) + 1)
            ranges[name] = range(start, stop)
        rules.write_text(original)
        bad = theorem(control.read_text())
        rules.write_text(source.read_text())
        locations = set(map(int, re.findall(rf'{module}[.]antt:(\d+):', bad.stdout)))
        if bad.returncode != 1 or any(not locations.intersection(span) for span in ranges.values()):
            raise ValueError('unexpected proof mutation result\n' + bad.stdout[:4500])
        print('PASS rejected', ', '.join(faults))

    reject('TransferRules', {
        'sibling': ('≡ field k j L', '≡ field k i L'),
        'known': ('cond b (run_body ctx types (code step', 'cond true (run_body ctx types (code step'),
        'loading': ('run_statement ctx types branch env', 'run_statement ctx types (M.Statement.cond (M.copy flag) on_clear on_set) env'),
    })
    reject('ParkedCopies', {
        'publish_frame': ('set_state Z.tables a.state', 'set_state Z.tables 0'),
        'resume': ('held (parked (reserve Δ))', 'held (vacant (reserve Δ))'),
        'cancel': ('(suspended z ∗ P)', '(suspended z)'),
    })

    reject('EntryRules', {
        'exchange-poll': ('[ ptr frame_ptr, ptr context_ptr ]', '[ ptr context_ptr, ptr frame_ptr ]'),
        'exchange-drop': ('[ ptr frame_ptr ]', '[]'),
    })

    reject('ReleaseRules', {
        'slot': ('get_elem? (own_slots e parent) 7', 'get_elem? (own_slots e parent) 6'),
        'clear': ('free 0 refl', 'free 3 refl'),
        'inner': ('free 2 refl', 'free 3 refl'),
    })


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kernels', action='store_true')
    options = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp), options.kernels)
