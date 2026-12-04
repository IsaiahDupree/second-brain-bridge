import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import HTTPServer

from serve_vault_transfer import Vault, handler
from prepare_memory_refresh_bundle import prepare
from query_live_memory import query


class MemoryRefreshTest(unittest.TestCase):
    def test_real_http_stage_index_verify_and_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp).resolve();source=base/'vault';source.mkdir()
            (source/'note.md').write_text('# Evidence\n\nAn engineering observation.\n')
            (source/'credentials.md').write_text('excluded name')
            token=base/'token';token.write_text('a'*64);token.chmod(0o600)
            vault=Vault(source);server=HTTPServer(('127.0.0.1',0),handler(vault,'a'*64))
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                bundle=base/'refresh.pyz';first=prepare(bundle);second=prepare(base/'second.pyz')
                self.assertEqual(first['sha256'],second['sha256'])
                out=base/'output';out.mkdir()
                run=subprocess.run([sys.executable,str(bundle),'--port',str(server.server_port),'--token',str(token),'--output',str(out),'--timeout','90'],capture_output=True,text=True,timeout=30,check=True)
                result=json.loads(run.stdout);self.assertTrue(result['verified']);self.assertFalse(result['registered'])
                self.assertEqual(result['note_count'],1);self.assertEqual(result['counts']['excluded_sensitive_name'],1)
                index=out/'knowledge.sqlite';self.assertEqual(hashlib.sha256(index.read_bytes()).hexdigest(),result['index_sha256'])
                found=query(index,{'action':'search','sha256':result['index_sha256'],'terms':['engineering'],'limit':5})
                self.assertEqual(found['results'][0]['source']['source_relative_path'],'note.md')
                with self.assertRaises(subprocess.CalledProcessError):
                    subprocess.run([sys.executable,str(bundle),'--port',str(server.server_port),'--token',str(token),'--output',str(out),'--timeout','90'],capture_output=True,text=True,timeout=30,check=True)
            finally:
                server.shutdown();server.server_close();vault.close();thread.join(timeout=2)


if __name__=='__main__':unittest.main()
