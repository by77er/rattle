#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Reject stale checker facts in the theorem of the original partial.rt."""
from pathlib import Path
import subprocess
import tempfile

from linked import HEADERS, HERE, ROOT, SOURCE, theorem_modules


def check(work):
    files, _ = theorem_modules(work, True)
    control = HERE / 'Derivation.antt'
    text = control.read_text()
    local = work / control.name
    files[files.index(f'Derivation.antt={control}')] = f'Derivation.antt={local}'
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
    # Each change demands a different result from the same checker.
    # Mutating five independent equalities together also tests that each
    # failure points to its own equation, not a downstream use of it.
    expected = {}
    for name, old, new in (
        ('scratch', 'lent_to 3', 'lent_to 2'),
        ('pair', 'on_field 0 0', 'on_field 0 1'),
        ('extra', 'a_tie 24', 'a_tie 23'),
        ('slots', 'pointing 21 7', 'pointing 21 6'),
        ('guard', 'flag_tested 8 24', 'flag_tested 8 23'),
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


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp))
