import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('build_metadata', Path(__file__).resolve().parents[1] / 'build-metadata.py')
metadata = importlib.util.module_from_spec(spec)
spec.loader.exec_module(metadata)


class BuildMetadataTests(unittest.TestCase):
    def test_registry_digest_must_be_a_valid_manifest_digest(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'metadata.json'
            for content in ({}, {'containerimage.digest': 'bad'}, {'containerimage.config.digest': 'sha256:' + 'a' * 64}):
                path.write_text(json.dumps(content))
                with self.assertRaises(ValueError):
                    metadata.image_digest('registry', path)
            path.write_text(json.dumps({'containerimage.digest': 'sha256:' + 'a' * 64}))
            self.assertEqual(metadata.image_digest('registry', path), 'sha256:' + 'a' * 64)

    def test_oci_uses_exported_manifest_and_checks_its_content(self):
        with tempfile.TemporaryDirectory() as directory:
            layout = Path(directory)
            blob = b'{"schemaVersion":2}'
            digest = hashlib.sha256(blob).hexdigest()
            (layout / 'blobs/sha256').mkdir(parents=True)
            manifest = layout / 'blobs/sha256' / digest
            manifest.write_bytes(blob)
            (layout / 'index.json').write_text(json.dumps({'manifests': [{'digest': 'sha256:' + digest}]}))
            self.assertEqual(metadata.image_digest('oci', layout), 'sha256:' + digest)
            manifest.write_bytes(b'tampered')
            with self.assertRaises(ValueError):
                metadata.image_digest('oci', layout)

    def test_oci_rejects_ambiguous_or_missing_root_descriptor(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            for manifests in ([], [{}, {}]):
                (path / 'index.json').write_text(json.dumps({'manifests': manifests}))
                with self.assertRaises(ValueError):
                    metadata.image_digest('oci', path)


if __name__ == '__main__':
    unittest.main()
