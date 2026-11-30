import hashlib
from pathlib import Path
import tempfile
import unittest

from build_index import build
from query_repository_snapshot import query
from query_repository_browser import is_environment as browser_is_environment
from query_repository_snapshot import is_environment as search_is_environment


class QueryTest(unittest.TestCase):
    def test_path_scoped_search_filters_before_limit_and_keeps_environment_accessible(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory).resolve();source=root/'notes';source.mkdir()
            (source/('a'*64+'.md')).write_text('# Project/venv_tools/Lib/site-packages/engine.py\n\nengineering engineering engineering\n')
            (source/('b'*64+'.md')).write_text('# Project/docs/design.md\n\nengineering\n')
            index=root/'knowledge.sqlite';build(source,index,'orion-repos-0');digest=hashlib.sha256(index.read_bytes()).hexdigest()
            req={'action':'search','sha256':digest,'terms':['engineering'],'limit':1}
            other=query(index,req);self.assertEqual(other['results'][0]['id'],'b'*64)
            self.assertEqual(other['search_scope'],'other');self.assertFalse(other['results'][0]['environment_path'])
            env=query(index,{**req,'scope':'environment'});self.assertEqual(env['results'][0]['id'],'a'*64)
            self.assertTrue(env['results'][0]['environment_path'])
            all_results=query(index,{**req,'scope':'all','limit':2});self.assertEqual(len(all_results['results']),2)
            with self.assertRaises(ValueError):query(index,{**req,'scope':'invalid'})
        for value in ('Repo/venv_abc/lib/x.py','Repo/node_modules/pkg/a.js','Repo/env/file.py','Repo/venvision/a.py','Repo/docs/a.md'):
            self.assertEqual(search_is_environment(value),browser_is_environment(value))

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
