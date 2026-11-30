#!/usr/bin/env python3
"""Exercise graph creation and safe upgrades against real local files and SQLite."""
import hashlib
import io
import json
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'orion'))
from build_index import build as build_index
from add_pdf_graph_projection import MARKER, PREFIX, build, graph_files


class GraphProjectionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.vault = self.root / 'vault'
        self.vault.mkdir(mode=0o700)
        (self.vault / '.obsidian').mkdir()
        (self.vault / 'Second Brain Projection').mkdir()
        self.hub = self.vault / 'Second Brain Projection.md'
        self.hub.write_bytes(b'# Second Brain\n')
        self.archive = self.root / 'overview.tar.gz'
        with tarfile.open(self.archive, 'w:gz') as tar:
            info = tarfile.TarInfo('Second Brain Projection.md')
            info.size = len(self.hub.read_bytes())
            tar.addfile(info, io.BytesIO(self.hub.read_bytes()))
        self.archive.chmod(0o600)
        self.archive_hash = hashlib.sha256(self.archive.read_bytes()).hexdigest()
        self.digest = hashlib.sha256(b'source PDF').hexdigest()
        self.document = {'sha256': self.digest, 'original_path': '/documents/Engineering Design.pdf'}
        self.page = {'source_type': 'pdf_page', 'source_sha256': self.digest,
                     'source_original_path': self.document['original_path'], 'page': 1,
                     'document_pages': 1, 'extraction_status': 'text_extracted',
                     'coverage': 'pdf_text_extraction_no_ocr'}
        self.manifest = self.root / 'manifest.json'
        self.manifest.write_text(json.dumps({'format': 'engineering-pdf-manifest-v1', 'documents': [self.document]}))
        self.manifest.chmod(0o600)
        notes = self.root / 'pages'
        notes.mkdir()
        (notes / (self.digest + '-p0001.md')).write_text('# Page\n\nMetadata: `' + json.dumps(self.page) + '`\n\nSource text\n')
        output = self.root / 'index.sqlite'
        build_index(notes, output, 'engineering-pdf-pages')
        index_hash = hashlib.sha256(output.read_bytes()).hexdigest()
        output.rename(self.root / ('engineering-pdf-pages-' + index_hash + '.sqlite'))
        self.registration = self.root / 'registration.json'
        self.registration.write_text(json.dumps({'source_id': 'engineering-pdf-pages', 'sha256': index_hash,
             'file': 'engineering-pdf-pages-' + index_hash + '.sqlite', 'documents': 1, 'note_count': 1,
             'manifest_sha256': hashlib.sha256(self.manifest.read_bytes()).hexdigest()}))
        self.registration.chmod(0o600)

    def run_projection(self, apply):
        return build(self.registration, self.manifest, self.archive, self.archive_hash, self.vault, apply)

    def test_create_is_idempotent_and_rejects_user_edits(self):
        self.assertFalse(self.run_projection(False)['applied'])
        self.assertTrue(self.run_projection(True)['applied'])
        self.assertTrue(self.run_projection(True)['already_present'])
        page = next((self.vault / PREFIX / 'Pages').glob('*.md'))
        self.assertIn('Engineering Design page 0001', page.name)
        self.assertIn('?pdf=' + self.digest + '-p0001', page.read_text())
        page.write_text(page.read_text() + '\nAn owner edit\n')
        with self.assertRaisesRegex(ValueError, 'differs'):
            self.run_projection(True)
        self.assertIn('An owner edit', page.read_text())

    def test_legacy_upgrade_preserves_backup(self):
        target = self.vault / PREFIX
        target.mkdir()
        for name, content in graph_files({self.digest: self.document}, {self.digest: [self.page]}, False).items():
            path = target / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        self.hub.write_bytes(self.hub.read_bytes() + MARKER.encode())
        self.assertTrue(self.run_projection(False)['upgrade'])
        result = self.run_projection(True)
        self.assertTrue(result['upgraded'])
        self.assertEqual(len(list(Path(result['backup']).rglob('*.md'))), 3)
        self.assertTrue(self.run_projection(True)['already_present'])


if __name__ == '__main__':
    unittest.main()
