import json
import tempfile
import unittest
from pathlib import Path

from normalize_claude_code_parts import normalize_parts


class ClaudePartsTests(unittest.TestCase):
    def test_large_real_session_is_split_with_provenance_and_no_tool_data(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            source, output = root / 'session.jsonl', root / 'out'
            output.mkdir()
            text = 'start-mark ' + ('é' * 1800000) + ' end-mark\x00'
            events = [
                {'type': 'user', 'message': {'role': 'user', 'content': text}},
                {'type': 'assistant', 'message': {'role': 'assistant', 'content': [
                    {'type': 'thinking', 'thinking': 'private thinking sentinel'},
                    {'type': 'tool_use', 'input': {'value': 'tool payload sentinel'}},
                    {'type': 'text', 'text': 'answer sentinel'}]}},
            ]
            source.write_text(''.join(json.dumps(e, ensure_ascii=False) + '\n' for e in events))
            result = normalize_parts(source, output, 'mac', 'project/session.jsonl')
            self.assertEqual(result['messages'], 2)
            self.assertGreater(result['parts'], 1)
            self.assertEqual(result['nul_replacements'], 1)
            bodies = [(output / name).read_text() for name in result['notes']]
            combined = ''.join(bodies)
            self.assertIn('start-mark ', combined)
            self.assertIn(' end-mark\ufffd', combined)
            self.assertIn('answer sentinel', combined)
            self.assertNotIn('private thinking sentinel', combined)
            self.assertNotIn('tool payload sentinel', combined)
            self.assertEqual(combined.count('é'), 1800000)
            for index, body in enumerate(bodies, 1):
                meta = json.loads(next(line[len('Metadata: `'):-1] for line in body.splitlines() if line.startswith('Metadata: `')))
                self.assertEqual(meta['part'], index)
                self.assertEqual(meta['parts'], len(bodies))
                self.assertEqual(meta['source_sha256'], result['source_sha256'])
                self.assertLess((output / result['notes'][index - 1]).stat().st_size, 4 * 1024 * 1024)
            with self.assertRaises(ValueError):
                normalize_parts(source, output, 'mac', 'project/session.jsonl')

    def test_invalid_input_leaves_no_partial_notes(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            source, output = root / 'session.jsonl', root / 'out'
            output.mkdir()
            source.write_text(json.dumps({'type': 'user', 'message': {'role': 'user', 'content': 'real text'}}) + '\n{invalid}\n')
            with self.assertRaisesRegex(ValueError, 'invalid JSON'):
                normalize_parts(source, output, 'mac', 'project/session.jsonl')
            self.assertEqual(list(output.iterdir()), [])
            link = root / 'link.jsonl'
            link.symlink_to(source)
            with self.assertRaises(ValueError):
                normalize_parts(link, output, 'mac', 'project/session.jsonl')


if __name__ == '__main__':
    unittest.main()
