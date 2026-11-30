#!/usr/bin/env python3
import hashlib
import json
from pathlib import Path
import tempfile
import threading
import unittest
from http.server import HTTPServer

from serve_vault_transfer import Vault, handler
from stage_live_vault import stage
from build_index import build as build_index
from query_live_memory import query
from verify_live_memory_index import verify


class StageTest(unittest.TestCase):
    def test_end_to_end_private_stage_and_reject_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            parent=Path(d).resolve();root=parent/'vault';root.mkdir();(root/'Research').mkdir()
            source=b'# Evidence\n\nAn ordinary engineering note.\n'
            (root/'Research'/'Note.md').write_bytes(source)
            (root/'Research'/'credentials.md').write_text('not sent')
            (root/'Research'/'unsafe.md').write_text('api_key = "abcdefghijklmno0123456789"')
            token=parent/'token';token.write_text('a'*64);token.chmod(0o600)
            vault=Vault(root);server=HTTPServer(('127.0.0.1',0),handler(vault,'a'*64))
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                dest=parent/'stage';base='http://127.0.0.1:'+str(server.server_port)
                result=stage(base,token,dest,30)
                self.assertEqual(result['counts']['included_files'],1)
                self.assertEqual(result['counts']['excluded_sensitive_name'],1)
                self.assertEqual(result['counts']['possible_secret'],1)
                manifest=json.loads((dest/'manifest.json').read_text());entry=manifest['files'][0]
                self.assertEqual(entry['source_relative_path'],'Research/Note.md')
                self.assertEqual(entry['source_sha256'],hashlib.sha256(source).hexdigest())
                self.assertIn(source,(dest/'notes'/entry['staged_file']).read_bytes())
                index=parent/'knowledge.sqlite';build_index(dest/'notes',index,'memory-vault-live')
                digest=hashlib.sha256(index.read_bytes()).hexdigest()
                checked=verify(index,digest,dest/'manifest.json',result['manifest_sha256'])
                self.assertEqual(checked['note_count'],1)
                results=query(index,{'action':'search','sha256':digest,'terms':['engineering'],'limit':5})
                self.assertEqual(results['results'][0]['source']['source_relative_path'],'Research/Note.md')
                self.assertEqual(results['results'][0]['title'],'Evidence')
                self.assertNotIn('Metadata:',results['results'][0]['snippet'])
                identifier=results['results'][0]['id']
                page=query(index,{'action':'read','sha256':digest,'id':identifier,'offset':0,'limit':12000})
                self.assertIn('An ordinary engineering note.',page['body'])
                self.assertNotIn('Metadata:',page['body'])
                with self.assertRaises(ValueError):query(index,{'action':'read','sha256':'0'*64,'id':identifier,'offset':0,'limit':100})
                with self.assertRaises(ValueError):verify(index,digest,dest/'manifest.json','0'*64)
                with self.assertRaises(ValueError):stage(base,token,dest,30)
            finally:server.shutdown();server.server_close();vault.close()


if __name__=='__main__':unittest.main()
