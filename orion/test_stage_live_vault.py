#!/usr/bin/env python3
import hashlib
import io
import json
import shutil
import subprocess
import sys
from pathlib import Path
import tempfile
import threading
import tarfile
import unittest
from http.server import HTTPServer

from serve_vault_transfer import Vault, handler
from stage_live_vault import stage
from build_index import build as build_index
from query_live_memory import query
from verify_live_memory_index import verify
from refresh_memory_projection import build as refresh_projection
from prepare_live_memory_projection_builder import prepare
from prepare_memory_graph_job import prepare as prepare_graph_job
from verify_repository_projection_preserved import verify as verify_repositories


class StageTest(unittest.TestCase):
    def test_end_to_end_private_stage_and_reject_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            parent=Path(d).resolve();root=parent/'vault';root.mkdir();(root/'Research').mkdir()
            source=b'# Evidence\n\nAn ordinary engineering note. See [[Other]].\n'
            (root/'Research'/'Note.md').write_bytes(source)
            (root/'Research'/'Other.md').write_text('# Other\n\nSecond note.\n')
            (root/'Research'/'credentials.md').write_text('not sent')
            (root/'Research'/'unsafe.md').write_text('api_key = "abcdefghijklmno0123456789"')
            token=parent/'token';token.write_text('a'*64);token.chmod(0o600)
            vault=Vault(root);server=HTTPServer(('127.0.0.1',0),handler(vault,'a'*64))
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                dest=parent/'stage';base='http://127.0.0.1:'+str(server.server_port)
                result=stage(base,token,dest,30)
                self.assertEqual(result['counts']['included_files'],2)
                self.assertEqual(result['counts']['excluded_sensitive_name'],1)
                self.assertEqual(result['counts']['possible_secret'],1)
                manifest=json.loads((dest/'manifest.json').read_text());entry=next(x for x in manifest['files'] if x['source_relative_path']=='Research/Note.md')
                self.assertEqual(entry['source_relative_path'],'Research/Note.md')
                self.assertEqual(entry['source_sha256'],hashlib.sha256(source).hexdigest())
                self.assertIn(source,(dest/'notes'/entry['staged_file']).read_bytes())
                index=parent/'knowledge.sqlite';build_index(dest/'notes',index,'memory-vault-live')
                digest=hashlib.sha256(index.read_bytes()).hexdigest()
                checked=verify(index,digest,dest/'manifest.json',result['manifest_sha256'])
                self.assertEqual(checked['note_count'],2)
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
                base_archive=parent/'old-graph.tar.gz'
                old={'Second Brain Projection.md':b'# Home\n\n[[Second Brain Projection/Memory Snapshot/Memory Snapshot|Memory Snapshot]]\n',
                     'Second Brain Projection/Memory Snapshot/Memory Snapshot.md':b'# Old memory\n',
                     'Second Brain Projection/Memory Snapshot/Notes/Old.md':b'# Old node\n',
                     'Second Brain Projection/Repository Snapshots/Files/Source.md':b'# Repository source\n'}
                with tarfile.open(base_archive,'w:gz') as tar:
                    for name,data in old.items():
                        info=tarfile.TarInfo(name);info.size=len(data);tar.addfile(info,io.BytesIO(data))
                out=parent/'new-graph.tar.gz';projected=refresh_projection(base_archive,index,out,hashlib.sha256(base_archive.read_bytes()).hexdigest(),digest)
                self.assertEqual(projected['counts']['memory_nodes'],2)
                self.assertEqual(projected['counts']['resolved_unique_edges'],1)
                with tarfile.open(out,'r:gz') as tar:
                    graph='\n'.join(tar.extractfile(item).read().decode() for item in tar)
                self.assertIn('/?orion_memory='+identifier,graph)
                self.assertNotIn('An ordinary engineering note.',graph)
                self.assertNotIn('# Old node',graph)
                unchanged=verify_repositories(base_archive,out,hashlib.sha256(base_archive.read_bytes()).hexdigest(),projected['archive_sha256'])
                self.assertEqual(unchanged['repository_files'],1)
                source=parent/'graph-source';source.mkdir();shutil.copyfile(base_archive,source/'base.tar.gz');shutil.copyfile(index,source/'memory.sqlite')
                graph_bundle=parent/'graph-job.pyz';pins={'base':hashlib.sha256(base_archive.read_bytes()).hexdigest(),'memory':digest}
                self.assertEqual(prepare_graph_job(graph_bundle,pins),prepare_graph_job(parent/'graph-copy.pyz',pins))
                graph_out=parent/'graph-job'/'out';graph_out.mkdir(parents=True)
                job=subprocess.run([sys.executable,str(graph_bundle),'--source',str(source),'--output',str(graph_out/'knowledge.sqlite'),'--source-id','memory-graph-refresh'],capture_output=True,text=True,check=True)
                coverage=json.loads(job.stdout);self.assertEqual(coverage['counts']['memory_nodes'],2)
                self.assertTrue(coverage['prefix'].startswith('Second Brain Projection/Memory Snapshot '))
                with tarfile.open(graph_out/'memory-graph-overlay.tar.gz','r:gz') as tar:
                    contents='\n'.join(tar.extractfile(item).read().decode() for item in tar)
                self.assertIn('[Read current indexed note]',contents)
                self.assertNotIn('An ordinary engineering note.',contents)
                bundle=parent/'refresh.pyz';pins=prepare(bundle)
                self.assertEqual(pins['sha256'],prepare(parent/'refresh-copy.pyz')['sha256'])
                copy=parent/'new-graph-copy.tar.gz'
                run=subprocess.run([sys.executable,str(bundle),'--base',str(base_archive),'--memory',str(index),'--output',str(copy),'--base-sha256',hashlib.sha256(base_archive.read_bytes()).hexdigest(),'--memory-sha256',digest],capture_output=True,text=True,check=True)
                self.assertEqual(json.loads(run.stdout)['counts']['resolved_unique_edges'],1)
                with self.assertRaises(ValueError):stage(base,token,dest,30)
            finally:server.shutdown();server.server_close();vault.close()


if __name__=='__main__':unittest.main()
