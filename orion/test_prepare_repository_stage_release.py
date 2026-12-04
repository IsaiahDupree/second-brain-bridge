import json
from pathlib import Path
import tempfile
import unittest

from prepare_repository_stage_release import prepare, sha


class RepositoryStageReleaseTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.old = self.root / 'old'; self.old.mkdir()
        (self.old / 'workers').mkdir(); (self.old / 'shared').mkdir()
        self.worker = self.old / 'workers/orion_workers.py'; self.worker.write_text('x = 1\n')
        self.schema = self.old / 'shared/orion-worker-job.schema.json'
        self.schema.write_text(json.dumps({'properties': {'job_type': {'enum': ['knowledge.vault_index', 'video.other']}}}))
        self.checker = self.old / 'workers/check_private_acl.ps1'; self.checker.write_text('# acl checker\n')
        self.launcher = self.old / 'launcher.ps1'
        self.launcher.write_text('$ErrorActionPreference = "Stop"\n$env:ORION_KNOWLEDGE_INDEX_REGISTRY = "existing"\n$env:ORION_KNOWLEDGE_ACL_CHECKER_SHA256 = "' + sha(self.checker) + '"\n')
        self.extra = self.old / 'keep.txt'; self.extra.write_text('existing runtime content')
        self.ext = self.root / 'extension'; self.ext.mkdir()
        (self.ext / 'orion_workers.py').write_text('x = 2\n')
        (self.ext / 'repository_stage_worker.py').write_text('y = 1\n')
        schema = json.loads(self.schema.read_text()); schema['properties']['job_type']['enum'].append('knowledge.repository_stage')
        (self.ext / 'orion-worker-job.schema.json').write_text(json.dumps(schema))
        names = ('orion_workers.py', 'repository_stage_worker.py', 'orion-worker-job.schema.json')
        manifest = {'deployed': False, 'job_type': 'knowledge.repository_stage', 'files': {name: sha(self.ext / name) for name in names},
                    'input_worker_sha256': sha(self.worker), 'input_schema_sha256': sha(self.schema)}
        (self.ext / 'manifest.json').write_text(json.dumps(manifest))
        self.source = self.root / 'source'; self.source.mkdir()
        self.bundle = self.root / 'bundle.pyz'; self.bundle.write_bytes(b'bundle')
        self.output = self.root / 'new'; self.registry = self.root / 'registry.json'

    def run_prepare(self):
        return prepare(self.old, self.ext, self.launcher, sha(self.launcher), self.output, self.registry,
                       self.source, self.bundle, sha(self.bundle), sha(self.checker), sha(self.ext / 'manifest.json'))

    def test_prepares_additive_release_and_pinned_registry(self):
        result = self.run_prepare()
        self.assertFalse(result['deployed'])
        self.assertEqual((self.output / 'keep.txt').read_text(), self.extra.read_text())
        self.assertEqual(self.worker.read_text(), 'x = 1\n')
        self.assertEqual((self.output / 'workers/orion_workers.py').read_text(), 'x = 2\n')
        entry = json.loads(self.registry.read_text())['repository_sets']['coding']
        self.assertEqual(entry['source_root'], str(self.source))
        self.assertEqual(entry['acl_checker_path'], str(self.output / 'workers/check_private_acl.ps1'))
        self.assertEqual(entry['handler_sha256'], sha(self.output / 'workers/repository_stage_worker.py'))
        self.assertEqual(result['registry_sha256'], sha(self.registry))
        launcher = (self.output / 'repository-stage-launcher.ps1').read_text()
        self.assertIn('ORION_KNOWLEDGE_INDEX_REGISTRY = "existing"', launcher)
        self.assertIn(str(self.registry), launcher)
        with self.assertRaises(ValueError): self.run_prepare()

    def test_rejects_changed_source_and_reparse_points(self):
        self.worker.write_text('changed\n')
        with self.assertRaisesRegex(ValueError, 'retained runtime changed'): self.run_prepare()
        self.worker.write_text('x = 1\n')
        (self.old / 'link').symlink_to(self.extra)
        with self.assertRaisesRegex(ValueError, 'reparse point'): self.run_prepare()
        self.assertFalse(self.output.exists())
        self.assertFalse(self.registry.exists())

    def test_rejects_manifest_or_bundle_pin_mismatch(self):
        with self.assertRaisesRegex(ValueError, 'manifest hash mismatch'):
            prepare(self.old, self.ext, self.launcher, sha(self.launcher), self.output, self.registry,
                    self.source, self.bundle, sha(self.bundle), sha(self.checker), '0' * 64)
        with self.assertRaisesRegex(ValueError, 'bundle hash mismatch'):
            prepare(self.old, self.ext, self.launcher, sha(self.launcher), self.output, self.registry,
                    self.source, self.bundle, '0' * 64, sha(self.checker), sha(self.ext / 'manifest.json'))


if __name__ == '__main__': unittest.main()
