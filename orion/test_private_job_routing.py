from pathlib import Path
import tempfile
import unittest

from private_job_routing import bind_private_root, create_private_job, job_path, recovery_records


class PrivateRoutingTest(unittest.TestCase):
    def test_restart_rejects_lost_or_changed_private_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            shared, private, other = (root / name for name in ('shared', 'private', 'other'))
            for directory in (shared, private, other):
                directory.mkdir()
            bind_private_root(shared, None)
            bind_private_root(shared, private)
            bind_private_root(shared, private)
            with self.assertRaisesRegex(RuntimeError, 'unavailable'):
                bind_private_root(shared, None)
            with self.assertRaisesRegex(RuntimeError, 'does not match'):
                bind_private_root(shared, other)

    def test_private_and_existing_jobs_recover_without_shadowing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            shared, private = root / 'shared', root / 'private'
            shared.mkdir(); private.mkdir()
            old_id, new_id = 'wrk_' + '1' * 32, 'wrk_' + '2' * 32
            old = shared / old_id
            old.mkdir(); (old / 'job.json').write_text('{}')
            new = create_private_job(shared, private, new_id)
            (new / 'job.json').write_text('{}')
            self.assertEqual(job_path(shared, private, old_id), old)
            self.assertEqual(job_path(shared, private, new_id), new)
            self.assertEqual(set(recovery_records(shared, private)), {old / 'job.json', new / 'job.json'})
            (shared / new_id).mkdir()
            with self.assertRaisesRegex(ValueError, 'ambiguous'):
                job_path(shared, private, new_id)
            (shared / new_id / 'job.json').write_text('{}')
            with self.assertRaisesRegex(ValueError, 'ambiguous'):
                recovery_records(shared, private)

    def test_rejects_invalid_ids_and_dangling_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            shared, private = root / 'shared', root / 'private'
            shared.mkdir(); private.mkdir()
            with self.assertRaisesRegex(ValueError, 'invalid job id'):
                create_private_job(shared, private, '../outside')
            job_id = 'wrk_' + '3' * 32
            (private / job_id).symlink_to(root / 'missing')
            with self.assertRaisesRegex(ValueError, 'link or reparse'):
                job_path(shared, private, job_id)


if __name__ == '__main__':
    unittest.main()
