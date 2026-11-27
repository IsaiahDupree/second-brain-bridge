import hashlib
from pathlib import Path
import tarfile
import tempfile
import unittest
from extract_vault_stage import extract

class VaultStageTest(unittest.TestCase):
    def test_real_tar_extracts_only_notes_and_checks_hash(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve(); source=base/'src';source.mkdir()
            (source/'note.md').write_text('# Research\n',encoding='utf8')
            (source/'attachment.png').write_bytes(b'not indexed')
            (source/'link.md').symlink_to(source/'note.md')
            archive=base/'vault.tar'
            with tarfile.open(archive,'w') as tf:
                for path in source.iterdir():tf.add(path,arcname=path.name,recursive=False)
            digest=hashlib.sha256(archive.read_bytes()).hexdigest()
            with self.assertRaisesRegex(ValueError,'hash mismatch'):
                extract(archive,base/'wrong','0'*64)
            result=extract(archive,base/'staged',digest)
            self.assertEqual(result['notes'],1)
            self.assertEqual((base/'staged/note.md').read_text(encoding='utf8'),'# Research\n')
            self.assertFalse((base/'staged/link.md').exists())
            self.assertFalse((base/'staged/attachment.png').exists())

if __name__=='__main__':unittest.main()
