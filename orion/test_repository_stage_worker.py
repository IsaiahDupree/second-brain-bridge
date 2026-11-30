import hashlib
import importlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest


class RepositoryStageWorkerTest(unittest.TestCase):
    def test_real_registry_and_bundle_pins(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve(); package = root / 'workers'; package.mkdir()
            (package / '__init__.py').write_text('')
            origin = Path(__file__).parent
            for name in ('knowledge_worker.py', 'repository_stage_worker.py', 'check_private_acl.ps1'):
                shutil.copyfile(origin / name, package / name)
            source = root / 'source'; source.mkdir()
            bundle = root / 'stage.pyz'; bundle.write_bytes(b'fixture bundle')
            sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
            registry = root / 'registry.json'
            checker = package / 'check_private_acl.ps1'
            entry = {'source_root':str(source), 'bundle_path':str(bundle), 'bundle_sha256':sha(bundle),
                     'handler_sha256':sha(package / 'repository_stage_worker.py'),
                     'acl_checker_path':str(checker), 'acl_checker_sha256':sha(checker)}
            registry.write_text(json.dumps({'schema_version':'1.0','repository_sets':{'coding':entry}}))
            old_registry = os.environ.get('ORION_REPOSITORY_STAGE_REGISTRY')
            old_checker = os.environ.get('ORION_KNOWLEDGE_ACL_CHECKER_SHA256')
            sys.path.insert(0, str(root))
            os.environ['ORION_REPOSITORY_STAGE_REGISTRY'] = str(registry)
            os.environ['ORION_KNOWLEDGE_ACL_CHECKER_SHA256'] = sha(checker)
            try:
                worker = importlib.import_module('workers.repository_stage_worker')
                params = {'repository_set_id':'coding', 'registry_sha256':sha(registry), 'bundle_sha256':sha(bundle), 'start':121, 'max_projects':5}
                normalized, profile, vram = worker.validate(params, root)
                self.assertEqual(normalized['timeout_sec'], 1800)
                self.assertEqual((profile, vram), ('cpu-heavy', 0))
                self.assertEqual(worker.wsl_path(r'C:\Users\Isaia\Documents\Coding'), '/mnt/c/Users/Isaia/Documents/Coding')
                with self.assertRaises(ValueError): worker.wsl_path(r'\\server\share\source')
                with self.assertRaises(ValueError): worker.validate({**params, 'max_projects':11}, root)
                with self.assertRaises(ValueError): worker.validate({**params, 'source_root':'/etc'}, root)
                bundle.write_bytes(b'changed')
                with self.assertRaisesRegex(ValueError, 'bundle hash mismatch'): worker.validate(params, root)
            finally:
                sys.path.remove(str(root))
                for name in list(sys.modules):
                    if name == 'workers' or name.startswith('workers.'): del sys.modules[name]
                for name, value in [('ORION_REPOSITORY_STAGE_REGISTRY', old_registry), ('ORION_KNOWLEDGE_ACL_CHECKER_SHA256', old_checker)]:
                    if value is None: os.environ.pop(name, None)
                    else: os.environ[name] = value


if __name__ == '__main__': unittest.main()
