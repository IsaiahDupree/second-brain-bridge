import tempfile
import unittest
from pathlib import Path

from inventory_repository_corpus import inventory


class InventoryTest(unittest.TestCase):
    def test_counts_projects_without_reading_excluded_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory).resolve();project=root/'project';project.mkdir();(project/'.git').mkdir()
            (project/'README.md').write_text('engineering notes')
            (project/'main.py').write_text('print(1)')
            (project/'password.txt').write_text('excluded')
            (project/'node_modules').mkdir();(project/'node_modules'/'library.js').write_text('excluded')
            (project/'venv_audio').mkdir();(project/'venv_audio'/'library.py').write_text('excluded')
            (project/'venvision').mkdir();(project/'venvision'/'README.md').write_text('kept')
            (project/'archive.zip').write_bytes(b'PK')
            result=inventory(root)
            self.assertEqual(result['projects'],1);self.assertEqual(result['top_level_git_projects'],1)
            self.assertEqual(result['counts']['eligible_files'],3)
            self.assertEqual(result['counts']['excluded_sensitive_name'],1)
            self.assertEqual(result['counts']['excluded_extension'],1)
            self.assertFalse(result['content_read'])
            self.assertEqual(result['coverage'],'filename_size_inventory_only_no_content_indexed')

    def test_linked_projects_are_not_followed(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory).resolve();target=root/'project';target.mkdir();(root/'alias').symlink_to(target)
            self.assertEqual(inventory(root)['projects'],1)

    def test_batches_preserve_resume_and_inventory_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory).resolve()
            for name in ['A','B','C']:
                p=root/name;p.mkdir();(p/'README.md').write_text(name)
            first=inventory(root,max_projects=2);second=inventory(root,start=first['next_index'],max_projects=2)
            self.assertEqual(first['projects'],2);self.assertEqual(first['next_index'],2)
            self.assertEqual(second['projects'],1);self.assertIsNone(second['next_index'])
            self.assertEqual(first['project_inventory_sha256'],second['project_inventory_sha256'])
            (root/'D').mkdir()
            self.assertNotEqual(first['project_inventory_sha256'],inventory(root)['project_inventory_sha256'])

    def test_exact_runtime_exclusion_does_not_hide_other_system_folders(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory).resolve();runtime=root/'AutoLofi_2'/'webui_forge_cu121_torch231'/'system';runtime.mkdir(parents=True)
            (runtime/'dependency.py').write_text('runtime')
            own=root/'another-project'/'system';own.mkdir(parents=True);(own/'module.py').write_text('project')
            result=inventory(root)
            self.assertEqual(result['counts']['excluded_runtime_directories'],1)
            self.assertEqual(result['counts']['eligible_files'],1)


if __name__=='__main__':unittest.main()
