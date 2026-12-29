#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Falsify a single index of each synchronous certificate after quotation."""
from pathlib import Path
import tempfile

from stack import fixtures, write, elaborate, need


def variants():
    yield 'Handled', 'stale original', 'read() as u16 + 1', 'read() as u16 + 2'
    yield 'Handled', 'missing propagated row', '("parse", ("Input.read" ∷ []))', '("parse", [])'
    yield 'Handled', 'wrong reply', '"()" "u8"', '"()" "u16"'
    yield 'Handled', 'character instead of byte offset', '205 211', '202 208'
    yield 'Handled', 'wrong invocation end', '624 660', '624 661'
    yield 'Handled', 'altered contract', '256 ) | Err _ ↦ ⊤', '256 ) | Err _ ↦ ⊥'
    yield 'Shadow', 'wrong scope extent', 'scope 2 83 149', 'scope 2 83 221'
    yield 'Shadow', 'lost enclosing action', '(2 ∷ 1 ∷ [])', '(2 ∷ [])'
    yield 'Shadow', 'bypassed inner action', 'input::parse(rattle_scope_site2_ref)', 'input::parse(rattle_scope_site1_ref)'
    yield 'Shadow', 'failed reinstatement', '"rattle_scope_site1_ref" (1 ∷ [])', '"rattle_scope_site2_ref" (1 ∷ [])'
    yield 'Counted', 'removed increment', '*calls += 1; ', ''
    yield 'Counted', 'uncharged publication', '647 713 1', '647 713 0'
    yield 'Counted', 'charged helper', '1382 1412 0', '1382 1412 1'
    yield 'Counted', 'wrong counter', '"u8" "calls"', '"u8" "other"'


def exercise(root):
    programs = dict(fixtures())
    for modules in programs.values():
        write(root, modules)
        elaborate(root, check=True, capture_output=True)
    for name, label, before, after in variants():
        modules = programs[name].copy()
        original = modules['StackWitness']
        need(before in original, 'stale mutation ' + label)
        modules['StackWitness'] = original.replace(before, after, 1)
        write(root, modules)
        result = elaborate(root, capture_output=True, text=True)
        log = result.stdout + result.stderr
        need(result.returncode and 'TypeMismatch: in `checked`' in log,
             f'expected a certificate mismatch for {label}\n{log[:1200]}')
        print('rejected', label)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as directory:
        exercise(Path(directory))
