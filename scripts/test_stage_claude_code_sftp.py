import tempfile
import unittest
from pathlib import Path

from stage_claude_code_sftp import inventory


class StageInventoryTests(unittest.TestCase):
    def test_real_sessions_are_separated_from_linked_and_dangling_sessions(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve() / 'projects'
            root.mkdir()
            project = root / 'project'
            project.mkdir()
            session = project / '01234567-0123-0123-0123-0123456789ab.jsonl'
            session.write_text('real session')
            (project / '11234567-0123-0123-0123-0123456789ab.jsonl').symlink_to(session)
            (project / '21234567-0123-0123-0123-0123456789ab.jsonl').symlink_to(root / 'missing')
            (project / 'ignore.txt').write_text('unrelated')
            files, skipped = inventory(root)
            self.assertEqual(len(files), 1)
            self.assertEqual(files[0]['size'], len('real session'))
            self.assertEqual(len(skipped), 2)
            self.assertTrue(all(x['reason'] == 'linked_session_not_followed' for x in skipped))

    def test_rejects_unsafe_or_case_colliding_paths(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve() / 'projects'
            root.mkdir()
            project = root / 'bad name'
            project.mkdir()
            (project / '01234567-0123-0123-0123-0123456789ab.jsonl').write_text('text')
            with self.assertRaisesRegex(ValueError, 'path component'):
                inventory(root)

    def test_explicit_archive_accepts_only_matching_relative_paths(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d).resolve()
            root, archive = base / 'projects', base / 'archive'
            (root / 'project').mkdir(parents=True)
            (archive / 'project').mkdir(parents=True)
            name = '01234567-0123-0123-0123-0123456789ab.jsonl'
            target = archive / 'project' / name
            target.write_text('archived session')
            link = root / 'project' / name
            link.symlink_to(target)
            files, skipped = inventory(root, [archive])
            self.assertEqual(len(files), 1)
            self.assertEqual(files[0]['link_target'], str(target))
            self.assertEqual(skipped, [])
            link.unlink()
            other = base / 'other.jsonl'
            other.write_text('outside')
            link.symlink_to(other)
            with self.assertRaisesRegex(ValueError, 'does not match archive'):
                inventory(root, [archive])


if __name__ == '__main__':
    unittest.main()
