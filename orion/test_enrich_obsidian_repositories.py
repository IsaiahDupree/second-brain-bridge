import hashlib
import io
import json
from pathlib import Path
import sqlite3
import tarfile
import tempfile
import unittest

from build_index import build as build_index
from compact_repository_projection import build as build_overview
from enrich_obsidian_conversations import sha
from enrich_obsidian_repositories import build, valid_source_path
from stage_repository_corpus import stage


class RepositoryGraphTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        source = self.root / 'source'; source.mkdir()
        for project, filename, text in [('Alpha', 'README.md', 'private text alpha'),
                                        ('Beta', 'README.md', 'private text beta')]:
            folder = source / project; folder.mkdir()
            (folder / filename).write_text('# ' + project + '\n' + text)
        self.snapshots = self.root / 'snapshots'; self.snapshots.mkdir()
        staged = self.snapshots / 'repository-batch0-8e7a05f7'
        receipt = stage(source, staged, max_projects=2)
        index_dir = self.snapshots / 'repository-index-batch0'; index_dir.mkdir()
        self.index = index_dir / 'knowledge.sqlite'
        build_index(staged / 'notes', self.index, 'orion-repos-0')
        self.reg = {'source_id': 'orion-repos-0', 'start_index': 0, 'note_count': 2,
                    'stage_manifest_sha256': receipt['manifest_sha256'],
                    'source_project_inventory_sha256': receipt['project_inventory_sha256'],
                    'sha256': sha(self.index)}
        self.base = self.root / 'base.tar.gz'
        with tarfile.open(self.base, 'w:gz') as archive:
            body = b'# Second Brain Projection\n'
            info = tarfile.TarInfo('Second Brain Projection.md'); info.size = len(body)
            archive.addfile(info, io.BytesIO(body))

    def tearDown(self):
        self.tmp.cleanup()

    def make(self, output):
        return build(self.base, sha(self.base), self.snapshots, [self.reg], output)

    def test_actual_staged_files_join_to_distinct_repository_hubs(self):
        output = self.root / 'projection.tar.gz'
        result = self.make(output)
        self.assertEqual(result['counts']['repository_file_nodes'], 2)
        self.assertEqual(result['counts']['repository_hubs'], 2)
        with tarfile.open(output, 'r:gz') as archive:
            files = {m.name: archive.extractfile(m).read().decode() for m in archive if m.isfile()}
        nodes = {k: v for k, v in files.items() if '/Files/' in k}
        hubs = {k: v for k, v in files.items() if '/Projects/' in k}
        self.assertEqual(len(nodes), 2)
        self.assertEqual(len(hubs), 2)
        self.assertTrue(any('Alpha/README.md' in v for v in nodes.values()))
        self.assertTrue(any('Beta/README.md' in v for v in nodes.values()))
        self.assertTrue(all('api/orion-repository-note?id=' in v for v in nodes.values()))
        self.assertFalse(any('private text alpha' in v or 'private text beta' in v for v in files.values()))
        self.assertIn('Repository Snapshots', files['Second Brain Projection.md'])
        with self.assertRaises(ValueError):
            self.make(output)

    def test_index_manifest_mismatch_fails_without_creating_output(self):
        con = sqlite3.connect(self.index)
        con.execute("UPDATE notes SET sha256=? WHERE rowid=(SELECT min(rowid) FROM notes)", ('0' * 64,))
        con.commit(); con.close()
        self.reg['sha256'] = sha(self.index)
        output = self.root / 'bad.tar.gz'
        with self.assertRaisesRegex(ValueError, 'join failed'):
            self.make(output)
        self.assertFalse(output.exists())

    def test_overview_counts_real_file_membership_and_omits_file_nodes(self):
        full = self.root / 'full.tar.gz'
        self.make(full)
        overview = self.root / 'overview.tar.gz'
        result = build_overview(full, sha(full), overview)
        self.assertEqual(result['repository_hubs'], 2)
        self.assertEqual(result['omitted_repository_file_notes'], 2)
        with tarfile.open(overview, 'r:gz') as archive:
            files = {m.name: archive.extractfile(m).read().decode() for m in archive if m.isfile()}
        self.assertFalse(any('/Repository Snapshots/Files/' in name for name in files))
        self.assertTrue(all('1 indexed source-file notes' in text for name, text in files.items()
                            if '/Repository Snapshots/Projects/' in name))
        self.assertIn('those file notes are not in this overview vault',
                      files['Second Brain Projection/Repository Snapshots/Repository Snapshots.md'])
        with self.assertRaisesRegex(ValueError, 'SHA-256 mismatch'):
            build_overview(full, '0' * 64, self.root / 'bad-overview.tar.gz')

    def test_legacy_first_batch_registration_without_start_index(self):
        self.reg.pop('start_index')
        result = self.make(self.root / 'legacy.tar.gz')
        self.assertEqual(result['counts']['repository_file_nodes'], 2)

    def test_source_path_validation(self):
        for path in ('../outside.md', '/absolute.md', 'folder/../escape.md', 'x\\y.md', 'x\x00y'):
            self.assertFalse(valid_source_path(path))
        self.assertTrue(valid_source_path('Alpha/docs/README.md'))


if __name__ == '__main__':
    unittest.main()
