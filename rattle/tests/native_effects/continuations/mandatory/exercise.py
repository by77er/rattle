#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Run the two-request case, then check the distinct reasons a reply can fail."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(ROOT/'compiler/cli/scoped'))
import check
from combined import Program
from lower import Diagnostic
import ports
import resolution


SOURCE = HERE/'review.rt'


def replace(text, old, new):
    if text.count(old) != 1 or old == new:
        raise ValueError(f'stale mutation: {old}')
    return text.replace(old, new)


class Mandatory(unittest.TestCase):
    def test_review(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp)/'out'
            check.check(output, [f'app={SOURCE}'], None, core=True, suspend=True, native=True)
            self.audit(output)

    def audit(self, output):
        subprocess.run([output/'checked/app'], check=True, timeout=15)
        proof = (output/'checked/Lib.antt').read_text()
        self.assertEqual(proof.count('pub charge_operand_'), 2)
        report = json.loads((output/'app/frames.json').read_text())
        by_function = {s['function']:s for s in report['awaits'] if s['kind'] == 'call'}
        self.assertTrue(by_function['mandatory']['handlers'][0]['operations'][0]['mandatory'])
        self.assertFalse(by_function['optional']['handlers'][0]['operations'][0]['mandatory'])

        source = SOURCE.read_text()
        program = Program(source)
        self.assertEqual((output/'app/src/review.rt').read_text(), program.code)
        # Even a type-correct weakening of the generated clause must be
        # refused before native compilation.
        condition = 'ensures { elim result [ None ↦ ⊥ | Some _ ↦ ⊤ ] }'
        with self.assertRaisesRegex(Diagnostic, 'suspension translation mismatch'):
            ports.validate(program.suspended, replace(program.code, condition, ''))

        compiler = os.environ.get('RATTLE', 'build/effects')
        options = ['--threads', '1', '--crate-name', 'app', '--library-crates', 'core']
        contracts = []
        for base in (ROOT/'bazel-bin/library/core/core', output/'resumable/resumable'):
            options.extend(['--interface', base.with_suffix('.rti'), '--codegen-interface', base.with_suffix('.rtc')])
            contracts.extend(['--contracts', base.with_suffix('.contracts')])

        def compile_variant(step, code):
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp)/'review.rt'
                path.write_text(code)
                args = [compiler, step, *options, '--output', Path(tmp)/'result']
                if step == 'theorem':
                    logic = (ROOT/'compiler/cli/requests/tests/logic.args').read_text().splitlines()
                    args.extend([*logic, *contracts, '--untracked', '--antt', f'Lib.antt={check.DEFAULT_PROOF}'])
                return subprocess.run([*args, path], cwd=ROOT, capture_output=True, text=True)

        for branch, error in [
            ('let a = k.resume(allow); let _b = k.resume(allow); a', 'may have been moved'),
            ('discard(k); loop {}', "`Continuation<bool>` doesn't implement `Drop`"),
            ('discard(k.resume(allow)); loop {}', "`Answer<bool>` doesn't implement `Drop`"),
            ('::resumable::once::Answer { value: allow }', 'has no visible field `value`'),
            ('return None', 'expected `Answer<bool>`'),
        ]:
            with self.subTest(branch=branch):
                bad = replace(source, 'k.resume(allow)', branch) + '\nfn discard<T: Drop>(_v: T) {}'
                result = compile_variant('mir', Program(bad).code)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(error, result.stderr)

        # Consume the linear receipt exactly once, but discard the plain
        # boolean that answer returns and report cancellation instead.
        wrong = replace(program.code, '::core::option::Option::Some(::resumable::once::answer(',
                        'let _ignored = ::resumable::once::answer(')
        wrong = replace(wrong, 'k.resume(true) } })) });',
                        'k.resume(true) } }); ::core::option::Option::None });')
        with self.assertRaisesRegex(Diagnostic, 'suspension port mismatch'):
            ports.validate(program.suspended, wrong)
        typed = compile_variant('mir', wrong)
        self.assertEqual(typed.returncode, 0, typed.stderr)
        silent = compile_variant('theorem', wrong)
        self.assertNotEqual(silent.returncode, 0)
        self.assertIn('mandatory-closure-', silent.stderr, silent.stderr)
        self.assertIn('goal returns', silent.stderr, silent.stderr)

        # An optional handler can refuse on exactly one branch. Ownership
        # accepts it, but the mandatory caller's theorem must not.
        refused = replace(source, 'once k => if last { k.resume(allow) } else { k.resume(true) }',
                          '=> if last { None } else { Some(true) }')
        code = Program(refused).code
        typed = compile_variant('mir', code)
        self.assertEqual(typed.returncode, 0, typed.stderr)
        false_contract = compile_variant('theorem', code)
        self.assertNotEqual(false_contract.returncode, 0)
        self.assertIn('`mandatory` has goals', false_contract.stderr, false_contract.stderr)
        self.assertIn('goal returns', false_contract.stderr, false_contract.stderr)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--extractor', type=Path)
    args = parser.parse_args()
    if args.extractor:
        resolution.EXTRACTOR = args.extractor.resolve()
    unittest.main(argv=[sys.argv[0]])
