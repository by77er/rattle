# SPDX-License-Identifier: Apache-2.0
"""Exercise the C0 manifest without a compiler build or developer checkout."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import reference


class ReferenceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)

    def test_cache_tracks_names_and_content(self):
        path = self.base/'part.oantt'
        path.write_bytes(b'checked')
        original = reference.cache(self.base)
        path.write_bytes(b'altered')
        self.assertNotEqual(original, reference.cache(self.base))
        path.write_bytes(b'checked')
        path.rename(self.base/'other.oantt')
        self.assertNotEqual(original, reference.cache(self.base))

    def test_missing_or_incomplete_modules(self):
        with self.assertRaisesRegex(ValueError, 'no checked modules'):
            reference.cache(self.base)
        (self.base/'empty.oantt').touch()
        with self.assertRaisesRegex(ValueError, 'nonempty file'):
            reference.cache(self.base)

    def test_redirected_tool(self):
        compiler = self.base/'effects'
        for name in ('first', 'second'):
            (self.base/name).write_text(name)
        compiler.symlink_to('first')
        original = reference.digest(compiler)
        self.assertEqual(original, reference.digest(self.base/'first'))
        compiler.unlink()
        compiler.symlink_to('second')
        self.assertNotEqual(original, reference.digest(compiler))

    def test_checks_without_overwrite(self):
        path = self.base/'inputs.json'
        data = dict(revision='a', tool_sha256={'effects': 'b'}, flags=['--core'])
        reference.record(path, data, False)
        reference.record(path, data, True)
        with self.assertRaises(FileExistsError):
            reference.record(path, {}, False)
        for name in data:
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, name):
                reference.record(path, {k:v for k, v in data.items() if k != name}, True)
        self.assertEqual(json.loads(path.read_text()), data)

    @patch('reference.git', side_effect=['a'*40, ' M changed.rt'])
    def test_dirty_sources(self, git):
        with self.assertRaisesRegex(ValueError, 'dirty source tree'):
            reference.snapshot(self.base, self.base)

    @patch('reference.git')
    def test_pinned_commits_must_match(self, git):
        pins = {'rattle-service':'a'*40, 'rattle-async':'b'*40}
        git.side_effect = [f'PINS = {pins!r}', 'a'*40, 'c'*40]
        with self.assertRaisesRegex(ValueError, 'rattle-async'):
            reference.libraries(self.base, 'd'*40, self.base)
