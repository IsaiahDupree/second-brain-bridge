import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from recover_repository_stage import recover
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


if __name__ == '__main__':
    unittest.main()
