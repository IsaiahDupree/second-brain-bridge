import hashlib
from pathlib import Path
import sqlite3
import tempfile
import unittest

from build_index import MAX_FILE, build, inventory


class IndexIntegration(unittest.TestCase):
    def test_real_vault_fts_and_failure_preserves_previous_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            source = base / 'vault'
            source.mkdir()
            (source / 'architecture.md').write_text('# Architecture\n\nTrace evidence to sources.\n')
            (source / 'nested').mkdir()
            (source / 'nested' / 'learning.md').write_text('# Learning\n\nReview source freshness.\n')
            (source / 'outside.md').symlink_to(base / 'not-a-note')
            target = base / 'snapshot.sqlite'
            receipt = build(source, target, 'test-vault')
            self.assertEqual(receipt['note_count'], '2')
            self.assertEqual(receipt['ignored_symlinks'], '1')
            with sqlite3.connect(f'file:{target}?mode=ro', uri=True) as db:
                hits = db.execute("SELECT notes.title FROM notes_fts JOIN notes ON notes.rowid=notes_fts.rowid WHERE notes_fts MATCH ?", ('freshness',)).fetchall()
                self.assertEqual(hits, [('Learning',)])
                self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            original = hashlib.sha256(target.read_bytes()).hexdigest()
            with (source / 'oversize.md').open('wb') as file:
                file.truncate(MAX_FILE + 1)
            with self.assertRaisesRegex(ValueError, 'exceeds limit'):
                build(source, target, 'test-vault')
            self.assertEqual(hashlib.sha256(target.read_bytes()).hexdigest(), original)
            self.assertEqual(list(base.glob('.brain-index-*')), [])

    def test_invalid_utf8_requires_opt_in_and_is_labeled(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); source = root / 'vault'; source.mkdir()
            (source / 'damaged.md').write_bytes(b'# Damaged\n\nSearchable evidence \xff remains.\n')
            output = root / 'snapshot.sqlite'
            with self.assertRaises(UnicodeDecodeError):
                build(source, output, 'test')
            self.assertFalse(output.exists())
            result = build(source, output, 'test', replace_invalid_utf8=True)
            self.assertEqual(result['lossy_notes'], '1')
            self.assertEqual(result['replacement_count'], '1')
            with sqlite3.connect(output) as db:
                self.assertEqual(db.execute('SELECT encoding,replacement_count FROM notes').fetchone(), ('utf8_replacement', 1))
                self.assertEqual(db.execute('SELECT count(*) FROM notes_fts WHERE notes_fts MATCH ?', ('evidence',)).fetchone()[0], 1)

    def test_output_inside_vault_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaisesRegex(ValueError, 'outside'):
                build(root, root / 'snapshot.sqlite', 'test')

    def test_inventory_detects_added_and_changed_notes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            note = root / 'first.md'
            note.write_text('first')
            before = inventory(root)
            (root / 'second.md').write_text('second')
            self.assertNotEqual(inventory(root), before)
            (root / 'second.md').unlink()
            note.write_text('a different size')
            self.assertNotEqual(inventory(root), before)


if __name__ == '__main__':
    unittest.main()
