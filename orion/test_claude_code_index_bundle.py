import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from prepare_claude_code_builder import prepare


class ClaudeIndexBundleTests(unittest.TestCase):
    def test_bundle_indexes_real_sessions_and_reports_skips(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve()
            app = root / 'bundle.pyz'
            first = prepare(app)
            second = prepare(root / 'second.pyz')
            self.assertEqual(first['sha256'], second['sha256'])
            source = root / 'source'; source.mkdir()
            project = source / 'project'; project.mkdir()
            (project / '01234567-0123-0123-0123-0123456789ab.jsonl').write_text(json.dumps({
                'type': 'user', 'message': {'role': 'user', 'content': 'Distinctive turbine assembly evidence.'}}) + '\n')
            (project / '11234567-0123-0123-0123-0123456789ab.jsonl').write_text('{invalid}\n')
            job = root / 'job'; job.mkdir(); out = job / 'out'; out.mkdir()
            result = subprocess.run([sys.executable, str(app), '--source', str(source), '--output', str(out / 'knowledge.sqlite'), '--source-id', 'claude-code-mac'], check=True, capture_output=True, text=True)
            summary = json.loads(result.stdout)
            self.assertEqual(summary['counts']['indexed'], 1)
            self.assertEqual(summary['counts']['skipped'], 1)
            coverage = json.loads((out / 'claude-coverage.json').read_text())
            self.assertEqual(coverage['counts']['messages'], 1)
            with sqlite3.connect(out / 'knowledge.sqlite') as db:
                self.assertEqual(db.execute('SELECT count(*) FROM notes_fts WHERE notes_fts MATCH ?', ('turbine',)).fetchone()[0], 1)
                self.assertEqual(db.execute("SELECT value FROM metadata WHERE key='source_id'").fetchone()[0], 'claude-code-mac')


if __name__ == '__main__':
    unittest.main()
