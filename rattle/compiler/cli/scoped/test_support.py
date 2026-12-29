# SPDX-License-Identifier: Apache-2.0
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import check


class SupportTests(unittest.TestCase):
    def test_snapshot_isolated_and_rejects_changed_proof(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(check, 'ROOT', Path(tmp)):
            proof = Path(tmp)/'effects/resumable/proofs/Lib.antt'
            proof.parent.mkdir(parents=True)
            proof.write_text('original')
            build = Path(tmp)/'build'
            item = build/'resumable.theorem.cache/contents'
            item.parent.mkdir(parents=True)
            item.write_bytes(b'checked')
            support = check.CheckedSupport()
            self.assertFalse(support.ready)
            support._keep(build)
            item.write_bytes(b'changed')
            copy = Path(tmp)/'copy'
            support._restore(copy)
            self.assertEqual((copy/item.relative_to(build)).read_bytes(), b'checked')
            proof.write_text('altered')
            with self.assertRaisesRegex(ValueError, 'sources changed'):
                support._restore(copy)

    def test_support_requires_native_core_suspension(self):
        for core, suspend, native in [(False, True, True), (True, False, True), (True, True, False)]:
            with self.assertRaisesRegex(ValueError, 'native core suspension'):
                check.check(None, [], None, core, suspend, native, _support=check.CheckedSupport())
