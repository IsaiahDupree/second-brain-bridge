import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from register_claude_code_index import register


class RegistryTests(unittest.TestCase):
    def test_register_preserves_existing_entries_and_rejects_stale_pin(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            source = root / 'sessions'; source.mkdir()
            builder = root / 'builder.pyz'; builder.write_bytes(b'real builder bytes')
            registry = root / 'registry.json'
            original = {'schema_version': '1.0', 'vaults': {'claude-code-orion': {'source_root': 'old', 'builder_sha256': 'old'}, 'research': {'source_root': 'retained'}}}
            raw = json.dumps(original).encode()
            registry.write_bytes(raw)
            old = hashlib.sha256(raw).hexdigest(); pin = hashlib.sha256(builder.read_bytes()).hexdigest()
            with self.assertRaisesRegex(ValueError, 'registry changed'):
                register(registry, source, builder, '0'*64, pin, root/'bad.jsonl')
            self.assertEqual(registry.read_bytes(), raw)
            result = register(registry, source, builder, old, pin, root/'receipt.jsonl')
            data = json.loads(registry.read_text())
            self.assertEqual(data['vaults']['research'], original['vaults']['research'])
            self.assertEqual(data['vaults']['claude-code-mac']['builder_sha256'], pin)
            self.assertEqual(result['registry_sha256'], hashlib.sha256(registry.read_bytes()).hexdigest())
            self.assertEqual((root / ('knowledge-index-projects-' + old + '.json')).read_bytes(), raw)


if __name__ == '__main__':
    unittest.main()
