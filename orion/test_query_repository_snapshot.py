import hashlib
from pathlib import Path
import tempfile
import unittest

from build_index import build
from query_repository_snapshot import query


class QueryTest(unittest.TestCase):
    def test_real_snapshot_search_read_and_integrity(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory).resolve();source=root/'notes';source.mkdir();identifier='a'*64
            (source/(identifier+'.md')).write_text('# project/README.md\n\nEngineering knowledge lives here.\n')
            path=root/'knowledge.sqlite';build(source,path,'orion-repos-0')
            digest=hashlib.sha256(path.read_bytes()).hexdigest()
            result=query(path,{'action':'search','sha256':digest,'terms':['engineering'],'limit':3})
            self.assertEqual(result['results'][0]['id'],identifier)
            read=query(path,{'action':'read','sha256':digest,'id':identifier,'offset':0,'limit':1000})
            self.assertIn('Engineering knowledge',read['body'])
            self.assertTrue(read['untrusted_source_text'])
            with self.assertRaises(ValueError):query(path,{'action':'read','sha256':digest,'id':'../../bad','offset':0,'limit':10})
            with self.assertRaises(ValueError):query(path,{'action':'search','sha256':'0'*64,'terms':['engineering'],'limit':3})


if __name__=='__main__':unittest.main()
