# SPDX-License-Identifier: Apache-2.0
"""Check coroutine method identities against the compiler's ItemId spec.

The standalone verdict can inspect the linked functions at given IDs but
doesn't import compiler specifications. Check the same IDs in one isolated
AnTT project, including the ID at which a linear future must lack a drop.
"""
import json
from pathlib import Path
import subprocess
import tempfile

from frame_binding import frames, nat


def _claims(files):
    seen = set()
    for path in files:
        for creator, rows in frames(path.read_text()).items():
            if creator in seen:
                raise ValueError(f'duplicate coroutine creator {creator}')
            seen.add(creator)
            [header] = rows['frame']
            _, poll, finish, drop, _, _, _, _, _, _, expected = header
            if drop not in ('-', expected):
                raise ValueError(f'inconsistent drop identity for {creator}')
            # The paths in compiler/lower/specs/Lowers.antt (functions_of).
            for impl, method, identity in (('Future', 'poll', poll),
                                           ('Future', 'finish', finish),
                                           ('Drop', 'drop', expected)):
                title = f'{method}_{creator}'
                yield f'''pub {title} :
    child_id (child_id (child_id {creator} (codes "future")) (codes "impl-{impl}"))
      (codes "{method}") ≡ {nat(identity)}
unfolding child_id
{title} = refl
'''


def check(root, files):
    """Check all .frames files together, skipping crates without coroutines."""
    claims = ''.join(_claims(files))
    if not claims:
        return
    root = Path(root).resolve()
    with tempfile.TemporaryDirectory(prefix='frame-methods-') as temporary:
        project = Path(temporary)
        src = project / 'src'
        specs = src / 'base/specs'
        specs.mkdir(parents=True)
        for name in ('Text.antt', 'Item.antt'):
            (specs / name).symlink_to(root / 'compiler/base/specs' / name)
        (project / 'antt-project.json').write_text(json.dumps({
            'name': 'Rattle',
            'mounts': {'std': str(root / 'antt/lib'), 'native': str(root / 'antt/lib/native'),
                       'RattleLemmas': str(root / 'compiler/lemmas')},
            'native-extensions': ['nat', 'char', 'string'],
        }))
        (src / 'Lib.antt').write_text('pub mod base\npub mod Ids\n')
        (src / 'base.antt').write_text('pub mod specs\n')
        (src / 'base/specs.antt').write_text('pub mod Text\npub mod Item\n')
        proof = src / 'Ids.antt'
        proof.write_text('''from Rattle.base.specs.Item use child_id
from RattleLemmas.Text use codes
from std.Path use ◌≡◌, refl
''' + claims)
        result = subprocess.run([root / 'build/antt', 'check', '-j', '1', '--no-cache', proof],
                                capture_output=True, text=True)
        if result.returncode:
            raise ValueError(f'coroutine method identity check failed\n{result.stdout}{result.stderr}')
