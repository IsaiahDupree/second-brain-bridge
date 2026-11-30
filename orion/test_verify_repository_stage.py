import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from stage_repository_corpus import stage
from verify_repository_stage import verify


class VerifyStageTest(unittest.TestCase):
    def test_real_stage_and_tamper_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve(); source = root / 'source'; source.mkdir()
            for name in ('Alpha', 'Beta'):
                project = source / name; project.mkdir(); (project / 'README.md').write_text('# ' + name)
            destination = root / 'stage'
            staged = stage(source, destination, start=0, max_projects=1)
            receipt = verify(source, destination, staged['manifest_sha256'])
            self.assertTrue(receipt['verified']); self.assertEqual(receipt['verified_files'], 1)
            manifest = json.loads((destination / 'manifest.json').read_text())
            note = destination / 'notes' / manifest['files'][0]['staged_file']
            original = note.read_bytes(); note.write_bytes(original + b'tampered')
            with self.assertRaisesRegex(ValueError, 'staged content mismatch'):
                verify(source, destination, staged['manifest_sha256'])
            note.write_bytes(original)
            (source / 'Alpha' / 'README.md').write_text('# Changed')
            with self.assertRaisesRegex(ValueError, 'source hash or length mismatch'):
                verify(source, destination, staged['manifest_sha256'])
            (source / 'Alpha' / 'README.md').write_text('# Alpha')
            (destination / 'notes' / 'extra.md').write_text('unexpected')
            with self.assertRaisesRegex(ValueError, 'inventory mismatch'):
                verify(source, destination, staged['manifest_sha256'])

    def test_rejects_wrong_manifest_and_project_inventory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve(); source = root / 'source'; source.mkdir()
            project = source / 'Alpha'; project.mkdir(); (project / 'README.md').write_text('# Alpha')
            destination = root / 'stage'; result = stage(source, destination)
            with self.assertRaisesRegex(ValueError, 'manifest hash mismatch'):
                verify(source, destination, '0' * 64)
            (source / 'Beta').mkdir()
            with self.assertRaisesRegex(ValueError, 'inventory changed'):
                verify(source, destination, result['manifest_sha256'])

    def test_root_only_and_rejects_symlink_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve(); source = root / 'source'; source.mkdir()
            (source / 'README.md').write_text('# Original')
            destination = root / 'stage'; result = stage(source, destination)
            self.assertEqual(verify(source, destination, result['manifest_sha256'])['verified_files'], 1)
            (source / 'README.md').unlink(); (source / 'README.md').symlink_to(root / 'other')
            (root / 'other').write_text('# Original')
            with self.assertRaisesRegex(ValueError, 'traverses a link'):
                verify(source, destination, result['manifest_sha256'])

    def test_rejects_forged_row_even_if_manifest_pin_is_updated(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve(); source = root / 'source'; source.mkdir()
            project = source / 'Alpha'; project.mkdir(); (project / 'README.md').write_text('# Alpha')
            destination = root / 'stage'; stage(source, destination)
            manifest_path = destination / 'manifest.json'
            data = json.loads(manifest_path.read_text())
            data['files'][0]['source_relative_path'] = '../outside.md'
            manifest_path.write_text(json.dumps(data))
            forged_hash = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
            with self.assertRaisesRegex(ValueError, 'invalid source path'):
                verify(source, destination, forged_hash)


if __name__ == '__main__': unittest.main()
