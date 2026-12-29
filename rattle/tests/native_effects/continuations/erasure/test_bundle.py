# SPDX-License-Identifier: Apache-2.0
"""Changes to an existing frame must fail even if all creators still exist."""
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

from bundle import sources
from correspondence import census_ids


FACTS = """frame 10 1 7 8 9 false 0 1 1 1
fields 0
shared 2 3 4
flag 0
var 7 false true InFrame 22 4 "slot"
stmt 1 55 9 "" await 3 4 5 6 1 1 1 0 4
"""
CENSUS = """coroutines 1
frame 10 10 20 30 40 source 8 9 1 1 1 40
field 10 0 0
shared 10 0 2 3 4
flag 10 0 0
var 10 0 7 InFrame false true
await 10 1 0 55 64 3 4 5 6 1 1 0 4
""".replace(' ', '\t')


class Census(unittest.TestCase):
    def test_stale_tables(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'body.frames'
            path.write_text(CENSUS)
            self.assertEqual(census_ids(FACTS, path), ['10'])
            for key in ['field', 'shared', 'flag', 'var', 'await']:
                with self.subTest(key=key), self.assertRaisesRegex(ValueError, 'stale '+key):
                    path.write_text(''.join(line for line in CENSUS.splitlines(True)
                                            if not line.startswith(key+'\t')))
                    census_ids(FACTS, path)
            path.write_text(CENSUS)
            for old, new in [('55 9', '55 8'), ('4 5 6', '4 5 7'), ('0 4\n', '4 0\n')]:
                with self.subTest(change=new), self.assertRaisesRegex(ValueError, 'stale await'):
                    census_ids(FACTS.replace(old, new), path)
            with self.assertRaisesRegex(ValueError, 'quoted creators'):
                census_ids(FACTS+FACTS, path)

    def test_missing_or_stale_crate(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            index = dict(format='rattle-suspension-source-1', crates={
                'app': dict(emitted_sha256=sha256(b'fn main() {}').hexdigest(), imports=[])})
            (root/'suspensions.json').write_text(json.dumps(index))
            (root/'app.frames').touch()
            with self.assertRaisesRegex(ValueError, 'incomplete crate'):
                list(sources(root))
            (root/'resumable.frames').touch()
            (root/'app/src').mkdir(parents=True)
            (root/'app/src/main.rt').write_text('fn main() { changed() }')
            with self.assertRaisesRegex(ValueError, 'emitted source changed'):
                list(sources(root))
            index['crates']['app']['imports'] = [{'crate':'missing'}]
            (root/'suspensions.json').write_text(json.dumps(index))
            with self.assertRaisesRegex(ValueError, 'stale or unordered imports'):
                list(sources(root))
