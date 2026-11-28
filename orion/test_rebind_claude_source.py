import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from rebind_claude_source import rebind


class RebindClaudeSourceTests(unittest.TestCase):
    def test_rebind_changes_only_source_and_checks_original_pins(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            source = root / 'new'; source.mkdir()
            registry = root / 'registry.json'
            original = {'schema_version': '1.0', 'vaults': {'claude-code-mac': {'source_root': 'old', 'builder_sha256': 'pin'}, 'research': {'source_root': 'other'}}}
            registry.write_text(json.dumps(original))
            before = hashlib.sha256(registry.read_bytes()).hexdigest()
            with self.assertRaisesRegex(ValueError, 'registered source changed'):
                rebind(registry, source, before, 'wrong', root / 'wrong.json')
            self.assertEqual(hashlib.sha256(registry.read_bytes()).hexdigest(), before)
            result = rebind(registry, source, before, 'old', root / 'receipt.json')
            after = json.loads(registry.read_text())
            self.assertEqual(after['vaults']['research'], original['vaults']['research'])
            self.assertEqual(after['vaults']['claude-code-mac'], {'source_root': str(source), 'builder_sha256': 'pin'})
            self.assertEqual(result['registry_sha256'], hashlib.sha256(registry.read_bytes()).hexdigest())


if __name__ == '__main__':
    unittest.main()
