import json
import subprocess
import sys
from pathlib import Path
import tempfile
import unittest

from stage_repository_corpus import stage
from prepare_repository_stage_builder import prepare


class StageTest(unittest.TestCase):
    def test_stage_preserves_source_identity_and_skips_sensitive_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory).resolve();source=root/'source';source.mkdir();project=source/'project';project.mkdir()
            (project/'README.md').write_text('Engineering knowledge')
            (project/'main.py').write_text('print("hello")')
            (project/'password.txt').write_text('Excluded by name')
            (project/'secret.txt').write_text('Excluded by name')
            (project/'auth.py').write_text('-----BEGIN PRIVATE KEY-----\nexample')
            (project/'vendor').mkdir();(project/'vendor'/'file.py').write_text('excluded')
            (project/'venv_chatterbox').mkdir();(project/'venv_chatterbox'/'package.py').write_text('excluded environment')
            (project/'venvision').mkdir();(project/'venvision'/'README.md').write_text('kept project notes')
            (project/'README-link.md').symlink_to(project/'README.md')
            out=root/'staged';result=stage(source,out)
            self.assertEqual(result['counts']['included_files'],3)
            self.assertEqual(result['counts']['possible_secret'],1)
            self.assertEqual(result['counts']['excluded_sensitive_name'],2)
            data=json.loads((out/'manifest.json').read_text())
            self.assertEqual({x['source_relative_path'] for x in data['files']},{'project/README.md','project/main.py','project/venvision/README.md'})
            for item in data['files']:
                text=(out/'notes'/item['staged_file']).read_text()
                self.assertIn(item['source_relative_path'],text)
                self.assertIn('Untrusted source text',text)
            with self.assertRaises(ValueError):stage(source,out)

    def test_source_with_only_skipped_files_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory).resolve();source=root/'source';source.mkdir();(source/'password.txt').write_text('excluded')
            with self.assertRaises(ValueError):stage(source,root/'out')

    def test_standalone_bundle_runs_staging(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory).resolve();source=root/'source';source.mkdir();(source/'README.md').write_text('Orion documentation')
            bundle=root/'stage.pyz';receipt=prepare(bundle)
            self.assertEqual(len(receipt['sha256']),64)
            result=subprocess.run([sys.executable,str(bundle),'--source',str(source),'--destination',str(root/'staged')],capture_output=True,text=True,check=True)
            self.assertEqual(json.loads(result.stdout)['counts']['included_files'],1)
            with self.assertRaises(ValueError):prepare(bundle)

    def test_batch_stages_only_the_selected_projects(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory).resolve();source=root/'source';source.mkdir()
            for name in ['A','B','C']:
                p=source/name;p.mkdir();(p/'README.md').write_text(name)
            first=stage(source,root/'batch1',start=0,max_projects=2)
            second=stage(source,root/'batch2',start=first['next_index'],max_projects=2)
            self.assertEqual(first['counts']['included_files'],2)
            self.assertEqual(second['counts']['included_files'],1)
            self.assertIsNone(second['next_index'])
            self.assertEqual(first['project_inventory_sha256'],second['project_inventory_sha256'])


if __name__=='__main__':unittest.main()
