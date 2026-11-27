import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

import knowledge_worker as worker


class RegisteredWorkerTest(unittest.TestCase):
    def test_private_routing_is_opt_in(self):
        previous = os.environ.pop('ORION_KNOWLEDGE_JOBS_ROOT', None)
        try:
            self.assertIsNone(worker.configured_private_root())
        finally:
            if previous is not None:
                os.environ['ORION_KNOWLEDGE_JOBS_ROOT'] = previous

    def test_real_registry_and_pins_fail_closed_on_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            source = root / 'vault'
            source.mkdir()
            (source / 'note.md').write_text('# Evidence\n')
            builder = root / 'builder.py'
            builder.write_text('print("test")\n')
            python = Path(sys.executable).resolve()
            builder_hash = worker.sha(builder)
            checker = Path(__file__).with_name('check_private_acl.ps1').resolve()
            registry = root / 'registry.json'
            registry.write_text(json.dumps({'schema_version': '1.0', 'vaults': {'test-vault': {
                'source_root': str(source), 'builder_path': str(builder), 'builder_sha256': builder_hash,
                'python_path': str(python), 'python_sha256': worker.sha(python),
                'handler_sha256': worker.sha(Path(worker.__file__).resolve()),
                'acl_checker_path': str(checker), 'acl_checker_sha256': worker.sha(checker),
            }}}))
            registry_hash = hashlib.sha256(registry.read_bytes()).hexdigest()
            previous = os.environ.get('ORION_KNOWLEDGE_INDEX_REGISTRY')
            os.environ['ORION_KNOWLEDGE_INDEX_REGISTRY'] = str(registry)
            try:
                params = {'vault_id': 'test-vault', 'registry_sha256': registry_hash, 'builder_sha256': builder_hash, 'timeout_sec': 90}
                normalized, profile, vram = worker.validate(params, root)
                self.assertEqual(normalized, params)
                self.assertEqual((profile, vram), ('cpu-heavy', 0))
                registry_data = json.loads(registry.read_text())
                registry_data['vaults']['test-vault']['invalid_utf8'] = 'replace'
                registry.write_text(json.dumps(registry_data))
                replacement_hash = hashlib.sha256(registry.read_bytes()).hexdigest()
                self.assertEqual(worker.registered('test-vault', replacement_hash, builder_hash)['invalid_utf8'], 'replace')
                registry_data['vaults']['test-vault']['invalid_utf8'] = 'ignore'
                registry.write_text(json.dumps(registry_data))
                invalid_hash = hashlib.sha256(registry.read_bytes()).hexdigest()
                with self.assertRaisesRegex(ValueError, 'UTF-8 policy'):
                    worker.registered('test-vault', invalid_hash, builder_hash)
                registry_data['vaults']['test-vault'].pop('invalid_utf8')
                registry.write_text(json.dumps(registry_data))
                params['registry_sha256'] = hashlib.sha256(registry.read_bytes()).hexdigest()
                if sys.platform != 'win32':
                    with self.assertRaisesRegex(RuntimeError, 'requires Orion Windows'):
                        worker.command({'params': normalized}, root, root, {})
                with self.assertRaisesRegex(ValueError, 'only registered'):
                    worker.validate({**params, 'source_root': '/etc'}, root)
                builder.write_text('print("changed")\n')
                with self.assertRaisesRegex(ValueError, 'builder hash mismatch'):
                    worker.validate(params, root)
            finally:
                if previous is None:
                    del os.environ['ORION_KNOWLEDGE_INDEX_REGISTRY']
                else:
                    os.environ['ORION_KNOWLEDGE_INDEX_REGISTRY'] = previous


if __name__ == '__main__':
    unittest.main()
