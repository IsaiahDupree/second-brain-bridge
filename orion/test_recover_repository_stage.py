import json
import io
import hashlib
from pathlib import Path
import sqlite3
import tempfile
import tarfile
import unittest

from recover_repository_stage import recover
from plan_recovered_repository_shards import plan, file_sha
from build_recovered_repository_shard import build as build_shard
from build_recovered_repository_shards import run as build_shards
from query_repository_snapshot import query
from enrich_obsidian_repositories import build as build_graph
from build_repository_browser import build as build_browser
from query_repository_browser import query as browse_folder
from stage_repository_corpus import stage


class RecoveryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.source = self.root / 'source'; self.source.mkdir()
        folder = self.source / 'Project'; folder.mkdir()
        for i in range(5):
            (folder / f'note-{i}.md').write_text(f'# Note {i}\nOriginal text {i}\n')
        self.stage = self.root / 'partial'
        receipt = stage(self.source, self.stage, start=0, max_projects=1)
        # The real staging code publishes this only after a complete pass; a
        # timeout leaves the already-written note files without the manifest.
        (self.stage / 'manifest.json').unlink()
        self.inventory = receipt['project_inventory_sha256']
        self.journal = self.root / 'recovery.sqlite'
        self.job = 'job_' + 'a' * 32

    def tearDown(self):
        self.tmp.cleanup()

    def run_pass(self, **kwargs):
        return recover(self.source, self.stage, self.journal, start=0, max_projects=1,
                       expected_inventory=self.inventory, stage_job=self.job, **kwargs)

    def test_checkpoint_resume_and_dated_partial_coverage(self):
        first = self.run_pass(max_new_items=2)
        self.assertEqual((first['status'], first['verified_files'], first['newly_verified']), ('pending', 2, 2))
        second = self.run_pass(max_new_items=2)
        self.assertEqual((second['status'], second['verified_files'], second['newly_verified']), ('pending', 4, 2))
        third = self.run_pass(max_new_items=2)
        self.assertEqual((third['status'], third['verified_files'], third['newly_verified']), ('verified_partial_snapshot', 5, 1))
        self.assertIn('partial', third['coverage'])
        with sqlite3.connect(self.journal) as db:
            rows = db.execute('SELECT rel,source_sha256,staged_sha256 FROM items').fetchall()
        self.assertEqual(len(rows), 5)
        self.assertTrue(all(rel.startswith('Project/') and len(a) == len(b) == 64 for rel, a, b in rows))
        self.assertFalse((self.stage / 'manifest.json').exists())

    def test_changed_previously_verified_file_fails_closed(self):
        self.run_pass(max_new_items=2)
        with sqlite3.connect(self.journal) as db:
            name = db.execute('SELECT name FROM items LIMIT 1').fetchone()[0]
        with (self.stage / 'notes' / name).open('ab') as f:
            f.write(b'tamper')
        with self.assertRaisesRegex(ValueError, 'previously verified staged file changed'):
            self.run_pass(max_new_items=2)

    def test_added_entry_or_project_inventory_change_fails(self):
        self.run_pass(max_new_items=1)
        (self.source / 'Another Project').mkdir()
        with self.assertRaisesRegex(ValueError, 'project inventory changed'):
            self.run_pass(max_new_items=2)

    def test_added_staged_file_changes_checkpoint_identity(self):
        self.run_pass(max_new_items=1)
        p = self.stage / 'notes' / ('b' * 64 + '.md')
        p.write_text('not a staged note')
        with self.assertRaisesRegex(ValueError, 'journal identity'):
            self.run_pass(max_new_items=2)

    def test_tampered_header_or_body_is_rejected(self):
        p = sorted((self.stage / 'notes').iterdir())[0]
        p.write_bytes(p.read_bytes() + b'changed')
        with self.assertRaisesRegex(ValueError, 'identity or filter mismatch'):
            self.run_pass(max_new_items=5)
        with sqlite3.connect(self.journal) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM items').fetchone()[0], 0)

    def test_shard_plan_requires_complete_checkpoint_and_preserves_partial_coverage(self):
        self.run_pass(max_new_items=2)
        output = self.root / 'plan.json'
        with self.assertRaisesRegex(ValueError, 'unverified'):
            plan(self.journal, file_sha(self.journal), output, stage_job=self.job,
                 expected_inventory=self.inventory, batch_base=66000, max_shard_items=2)
        self.assertFalse(output.exists())
        self.run_pass(max_new_items=5)
        result = plan(self.journal, file_sha(self.journal), output, stage_job=self.job,
                      expected_inventory=self.inventory, batch_base=66000, max_shard_items=2)
        self.assertEqual((result['files'], result['shards']), (5, 3))
        doc = json.loads(output.read_text())
        self.assertEqual([s['files'] for s in doc['shards']], [2, 2, 1])
        self.assertEqual([s['batch'] for s in doc['shards']], [66000, 66001, 66002])
        self.assertIn('partial', doc['coverage'])
        with self.assertRaises(ValueError):
            plan(self.journal, file_sha(self.journal), output, stage_job=self.job,
                 expected_inventory=self.inventory, batch_base=66000)

    def test_real_recovered_shard_is_searchable_and_source_linked(self):
        self.run_pass(max_new_items=5)
        plan_path = self.root / 'plan.json'
        plan(self.journal, file_sha(self.journal), plan_path, stage_job=self.job,
             expected_inventory=self.inventory, batch_base=66000, max_shard_items=2)
        result = build_shard(self.journal, file_sha(self.journal), plan_path, file_sha(plan_path),
                             self.stage, self.root, 66000)
        self.assertEqual(result['note_count'], 2)
        self.assertIn('partial', result['coverage'])
        index = self.root / 'repository-index-batch66000' / 'knowledge.sqlite'
        found = query(index, {'action': 'search', 'sha256': file_sha(index), 'terms': ['original'], 'limit': 5},
                      source_id='orion-repos-66000')
        self.assertEqual(len(found['results']), 2)
        identifier = found['results'][0]['id']
        note = query(index, {'action': 'read', 'sha256': file_sha(index), 'id': identifier, 'offset': 0, 'limit': 1000},
                     source_id='orion-repos-66000')
        self.assertIn('Original text', note['body'])
        self.assertEqual(note['coverage'], 'recovered_partial_interrupted_repository_stage')
        manifest = json.loads((self.root / 'repository-batch66000-recovered' / 'manifest.json').read_text())
        self.assertEqual(manifest['batch'], 66000)
        self.assertEqual(manifest['source_start_index'], 0)
        self.assertIn('partial', manifest['coverage'])
        base = self.root / 'base.tar.gz'
        with tarfile.open(base, 'w:gz') as archive:
            body = b'# Second Brain Projection\n'
            info = tarfile.TarInfo('Second Brain Projection.md'); info.size = len(body)
            archive.addfile(info, io.BytesIO(body))
        registration = {'source_id': 'orion-repos-66000', 'source_start_index': 0,
                        'source_project_inventory_sha256': self.inventory, 'note_count': 2,
                        'coverage': result['coverage'], 'sha256': result['index_sha256'],
                        'stage_manifest_sha256': result['manifest_sha256']}
        graph = self.root / 'graph.tar.gz'
        projected = build_graph(base, file_sha(base), self.root, [registration], graph)
        self.assertEqual(projected['counts']['repository_file_nodes'], 2)
        with tarfile.open(graph, 'r:gz') as archive:
            bodies = [archive.extractfile(m).read().decode() for m in archive if '/Files/' in m.name]
        self.assertTrue(all('recovered partial interrupted' in body for body in bodies))
        browser = self.root / 'browser.sqlite'
        build_browser(graph, file_sha(graph), browser)
        folder = hashlib.sha256(b'Project').hexdigest()[:16]
        first = browse_folder(browser, file_sha(browser), folder, 0, 1)
        second = browse_folder(browser, file_sha(browser), folder, first['next_offset'], 1)
        self.assertEqual(first['total'], 2)
        self.assertIsNone(second['next_offset'])
        self.assertTrue(all(page['files'][0]['coverage'] == 'recovered_partial_interrupted_repository_stage' for page in (first, second)))
        with self.assertRaisesRegex(ValueError, 'already exists'):
            build_shard(self.journal, file_sha(self.journal), plan_path, file_sha(plan_path),
                        self.stage, self.root, 66000)

    def test_sequential_shards_resume_without_overwriting_outputs(self):
        self.run_pass(max_new_items=5)
        plan_path = self.root / 'plan.json'
        plan(self.journal, file_sha(self.journal), plan_path, stage_job=self.job,
             expected_inventory=self.inventory, batch_base=66000, max_shard_items=2)
        receipts = self.root / 'receipts'
        args = (self.journal, file_sha(self.journal), plan_path, file_sha(plan_path), self.stage, self.root, receipts, 66001, 66002)
        first = build_shards(*args)
        self.assertEqual((first['shards'], first['files']), (2, 3))
        again = build_shards(*args)
        self.assertEqual(first, again)
        (receipts / '66001.json').unlink()
        with self.assertRaisesRegex(ValueError, 'unreceipted'):
            build_shards(*args)


if __name__ == '__main__':
    unittest.main()
