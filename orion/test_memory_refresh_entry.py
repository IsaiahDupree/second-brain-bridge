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
from prepare_typed_memory_query import prepare as prepare_query
from query_live_memory import query
from query_typed_memory import query_job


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
                jobs=base/'jobs';jobs.mkdir();job_id='wrk_'+'1'*32
                job=jobs/job_id;job.mkdir();out=job/'out';out.mkdir()
                run=subprocess.run([sys.executable,str(bundle),'--port',str(server.server_port),'--token',str(token),'--output',str(out),'--timeout','90'],capture_output=True,text=True,timeout=30,check=True)
                result=json.loads(run.stdout);self.assertTrue(result['verified']);self.assertFalse(result['registered'])
                self.assertEqual(result['note_count'],1);self.assertEqual(result['counts']['excluded_sensitive_name'],1)
                index=out/'knowledge.sqlite';self.assertEqual(hashlib.sha256(index.read_bytes()).hexdigest(),result['index_sha256'])
                found=query(index,{'action':'search','sha256':result['index_sha256'],'terms':['engineering'],'limit':5})
                self.assertEqual(found['results'][0]['source']['source_relative_path'],'note.md')
                typed=query_job(jobs,{'job_id':job_id,'action':'search','sha256':result['index_sha256'],'terms':['engineering'],'limit':5})
                self.assertEqual(typed['job_id'],job_id)
                self.assertEqual(typed['results'][0]['id'],found['results'][0]['id'])
                page=query_job(jobs,{'job_id':job_id,'action':'read','sha256':result['index_sha256'],'id':typed['results'][0]['id'],'offset':0,'limit':1000})
                self.assertIn('An engineering observation.',page['body'])
                with self.assertRaises(ValueError):
                    query_job(jobs,{'job_id':'../../outside','action':'search','sha256':result['index_sha256'],'terms':['engineering'],'limit':5})
                with self.assertRaises(ValueError):
                    query_job(jobs,{'job_id':job_id,'action':'search','sha256':'0'*64,'terms':['engineering'],'limit':5})
                linked=jobs/('wrk_'+'2'*32);linked.symlink_to(job,target_is_directory=True)
                with self.assertRaises(ValueError):
                    query_job(jobs,{'job_id':linked.name,'action':'search','sha256':result['index_sha256'],'terms':['engineering'],'limit':5})
                self.assertEqual(prepare_query(base/'query.pyz')['sha256'],prepare_query(base/'query-copy.pyz')['sha256'])
                with self.assertRaises(subprocess.CalledProcessError):
                    subprocess.run([sys.executable,str(bundle),'--port',str(server.server_port),'--token',str(token),'--output',str(out),'--timeout','90'],capture_output=True,text=True,timeout=30,check=True)
            finally:
                server.shutdown();server.server_close();vault.close();thread.join(timeout=2)


if __name__=='__main__':unittest.main()
