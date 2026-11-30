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
from build_repository_browser import build as build_browser
from query_repository_browser import index_path, query as query_browser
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
        self.assertTrue(all('?repository=' in text for name, text in files.items()
                            if '/Repository Snapshots/Projects/' in name))
        self.assertIn('those file notes are not in this overview vault',
                      files['Second Brain Projection/Repository Snapshots/Repository Snapshots.md'])
        with self.assertRaisesRegex(ValueError, 'SHA-256 mismatch'):
            build_overview(full, '0' * 64, self.root / 'bad-overview.tar.gz')

    def test_repository_browser_reads_real_generated_membership(self):
        full = self.root / 'full.tar.gz'; self.make(full)
        index = self.root / 'browser.sqlite'; result = build_browser(full, sha(full), index)
        self.assertEqual((result['files'], result['folders']), (2, 2))
        folder = hashlib.sha256(b'Alpha').hexdigest()[:16]
        page = query_browser(index, sha(index), folder, 0, 1)
        self.assertEqual(page['name'], 'Alpha')
        self.assertEqual(page['total'], 1)
        self.assertEqual(page['files'][0]['path'], 'Alpha/README.md')
        self.assertEqual(page['files'][0]['batch'], 0)
        self.assertEqual(page['files'][0]['coverage'], 'filtered_orion_coding_batch_snapshot')
        self.assertIsNone(page['next_offset'])
        with sqlite3.connect(index) as db:
            db.execute('INSERT INTO files VALUES (?,?,?,?,?)', (folder, 'Alpha/venv_tools/lib/site-packages/example.py', 'a'*64, 0, 'filtered_orion_coding_batch_snapshot'))
        digest=sha(index)
        other=query_browser(index,digest,folder,0,10,'other')
        environment=query_browser(index,digest,folder,0,10,'environment')
        self.assertEqual((other['all_count'],other['environment_count'],other['total']), (2,1,1))
        self.assertEqual(other['files'][0]['path'],'Alpha/README.md')
        self.assertTrue(environment['files'][0]['environment_path'])
        with self.assertRaises(ValueError): query_browser(index, sha(index), '../bad', 0, 1)
        with self.assertRaises(ValueError): query_browser(index, '0' * 64, folder, 0, 1)

    def test_legacy_first_batch_registration_without_start_index(self):
        self.reg.pop('start_index')
        result = self.make(self.root / 'legacy.tar.gz')
        self.assertEqual(result['counts']['repository_file_nodes'], 2)

    def test_new_environment_filtered_stage_is_graph_compatible(self):
        (self.snapshots/'repository-batch0-8e7a05f7').rename(self.snapshots/'repository-batch0-85fa3d3b')
        result = self.make(self.root/'new-stage.tar.gz')
        self.assertEqual(result['counts']['repository_file_nodes'],2)

    def test_source_path_validation(self):
        for path in ('../outside.md', '/absolute.md', 'folder/../escape.md', 'x\\y.md', 'x\x00y'):
            self.assertFalse(valid_source_path(path))
        self.assertTrue(valid_source_path('Alpha/docs/README.md'))

    def test_browser_snapshot_name_cannot_escape_private_directory(self):
        self.assertEqual(index_path('repository-browser-20261130-v2.sqlite').name,
                         'repository-browser-20261130-v2.sqlite')
        for name in ('../repository-browser-x.sqlite', 'repository-browser-../x.sqlite',
                     'repository-browser-x.sqlite/other', 'repository-browser-x.db', ''):
            with self.assertRaises(ValueError):
                index_path(name)


if __name__ == '__main__':
    unittest.main()
