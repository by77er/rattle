# SPDX-License-Identifier: Apache-2.0
"""Provenance controls. Set SCOPED_BUNDLE to a certified input + handled example
and REQUEST_EXTRACTOR to its request tool to replay the actual native inventory.
"""
import importlib.util
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

# compiler/cli/requests has its own top-level module named certify.
spec = importlib.util.spec_from_file_location('erasure_certify', Path(__file__).with_name('certify.py'))
wrapper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wrapper)
CASES = wrapper.ROOT/'tests/native_effects/resumable'


class Certification(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.directory = Path(folder.name)
        self.output = self.directory/'published'
        self.inputs = []
        for crate, filename in [('input', 'input.rt'), ('app', 'handled.rt')]:
            src = self.directory/filename
            shutil.copyfile(CASES/filename, src)
            self.inputs.append(f'{crate}={src}')

    def test_publication_barrier(self):
        def build(path, *_args, **_options):
            path.mkdir()
            (path/'input.frames').write_text('original')

        def reject(path, headers, kernels):
            raise ValueError('linked proof failed')

        def mutate(path, headers, kernels):
            (path/'input.frames').write_text('changed')

        def edit(path, headers, kernels):
            (self.directory/'handled.rt').write_text('new source')

        with patch.object(wrapper.scoped, 'check', build), patch.object(wrapper, 'validate'):
            for change, error in [(reject, 'proof failed'), (mutate, 'changed'), (edit, 'changed')]:
                with self.subTest(change=change), patch.object(wrapper.bundle, 'check', change):
                    with self.assertRaisesRegex(ValueError, error):
                        wrapper.certify(self.output, self.inputs)
                    self.assertFalse(self.output.exists())

    @unittest.skipUnless(os.environ.get('SCOPED_BUNDLE'), 'requires a native cross-crate bundle')
    def test_real_bundle(self):
        original = Path(os.environ['SCOPED_BUNDLE']).resolve()
        tool = os.environ.get('REQUEST_EXTRACTOR', wrapper.resolution.EXTRACTOR)
        with patch.object(wrapper.resolution, 'EXTRACTOR', Path(tool)):
            wrapper.validate(original, wrapper.originals(self.inputs))
            for artifact in ('input/src/input.rt', 'input/effects.json', 'app/src/handled.rt',
                             'routes.json', 'suspensions.json', 'input.ir', 'app.frames',
                             'resumable.frames', 'app/frames.json', 'checked/Lib.antt'):
                def stale(stage, *_args, **_options):
                    shutil.copytree(original, stage)
                    path = stage/artifact
                    path.write_bytes(path.read_bytes()+b' ')

                with self.subTest(artifact=artifact), patch.object(wrapper.scoped, 'check', stale), \
                        patch.object(wrapper.bundle, 'check') as proof:
                    with self.assertRaisesRegex(ValueError, 'stale staged artifact'):
                        wrapper.certify(self.output, self.inputs)
                    proof.assert_not_called()
                    self.assertFalse(self.output.exists())


if __name__ == '__main__':
    unittest.main()
