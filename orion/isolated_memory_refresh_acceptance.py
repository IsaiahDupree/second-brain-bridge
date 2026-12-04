"""Exercise the prepared typed memory refresh in a disposable Orion queue.

The transfer server is a separate two-file fixture, not the owner's vault.
The live control API and queue are not modified.
"""
import hashlib
import base64
import json
import os
from pathlib import Path
import queue
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import uuid


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    if sys.platform!='win32' or len(sys.argv) not in (7,8,10) or (len(sys.argv)==8 and sys.argv[7]!='--client-handoff') or (len(sys.argv)==10 and sys.argv[7]!='--registration-handoff'):raise ValueError('expected extension, bundle, fixture token, port, query bundle and pin on Orion Windows')
    handoff=len(sys.argv) in (8,10)
    registration_handoff=len(sys.argv)==10
    extension,bundle,source_token=(Path(x).resolve(strict=True) for x in sys.argv[1:4]);port=int(sys.argv[4])
    query_bundle=Path(sys.argv[5]).resolve(strict=True);query_sha=sys.argv[6]
    if len(query_sha)!=64 or any(c not in '0123456789abcdef' for c in query_sha) or sha(query_bundle)!=query_sha:raise ValueError('query bundle pin mismatch')
    if registration_handoff:
        publisher=Path(sys.argv[8]).resolve(strict=True);publisher_sha=sys.argv[9]
        if len(publisher_sha)!=64 or any(c not in '0123456789abcdef' for c in publisher_sha) or sha(publisher)!=publisher_sha:raise ValueError('publisher pin mismatch')
    if not 1024<=port<=65535:raise ValueError('invalid fixture port')
    old=Path('C:/orion/releases/orion-control-plane-everreach-native-20261127').resolve(strict=True)
    private_parent=Path('C:/Users/Isaia/AppData/Local/SecondBrainOrion/private/knowledge-stage-v4').resolve(strict=True)
    expected=json.loads((extension/'manifest.json').read_text())
    if expected.get('deployed') is not False or expected.get('job_type')!='knowledge.memory_refresh':raise ValueError('invalid extension')
    if sha(old/'workers/orion_workers.py')!=expected['input_worker_sha256'] or sha(old/'shared/orion-worker-job.schema.json')!=expected['input_schema_sha256']:raise ValueError('retained runtime changed')
    for name,digest in expected['files'].items():
        if name not in ('orion_workers.py','orion-worker-job.schema.json','memory_refresh_worker.py') or sha(extension/name)!=digest:raise ValueError('extension pin mismatch')
    if sha(bundle)!='7246ea764a6588a289e2ca4f24d7623aecdb648d58edf9a8468c55864163620f':raise ValueError('bundle pin mismatch')
    checker=old/'workers/check_private_acl.ps1'
    if sha(checker)!='89d3f3eb1fc188b8f0458abf73a9546ba6451e1e24f9de27f091762a5738ff5a':raise ValueError('ACL checker pin mismatch')
    def acl(path,recurse=False):
        args=[str(Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'),'-NoProfile','-NonInteractive','-File',str(checker),'-Path',str(path)]
        if recurse:args.append('-Recurse')
        result=subprocess.run(args,capture_output=True,text=True,timeout=180,check=True)
        if json.loads(result.stdout).get('private_allowlist_pass') is not True:raise RuntimeError('private ACL rejected')
    for path in (private_parent,extension,bundle,source_token,query_bundle):acl(path,recurse=path==extension)
    if registration_handoff:acl(publisher)
    with tempfile.TemporaryDirectory(prefix='memory-refresh-acceptance-',dir=private_parent) as temp:
        base=Path(temp).resolve();acl(base);root=base/'runtime';root.mkdir()
        for name in ('control-api','workers','shared','modeling','host-agent'):
            shutil.copytree(old/name,root/name,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        for source,dest in [('orion_workers.py','workers/orion_workers.py'),('orion-worker-job.schema.json','shared/orion-worker-job.schema.json'),('memory_refresh_worker.py','workers/memory_refresh_worker.py')]:
            shutil.copy2(extension/source,root/dest)
            if sha(root/dest)!=expected['files'][source]:raise ValueError('copied extension changed')
        home=base/'control';home.mkdir();work=base/'work';(work/'jobs').mkdir(parents=True);(work/'inputs').mkdir();private=base/'private';private.mkdir()
        api_token=source_token.read_text('ascii') if registration_handoff else secrets.token_hex(32);tokenfile=home/'token';tokenfile.write_text(api_token,encoding='ascii')
        new_checker=root/'workers/check_private_acl.ps1';python=Path(sys.executable).resolve(strict=True)
        entry={'bundle_path':str(bundle),'bundle_sha256':sha(bundle),'python_path':str(python),'python_sha256':sha(python),'token_path':str(source_token),'port':port,
               'handler_sha256':sha(root/'workers/memory_refresh_worker.py'),'acl_checker_path':str(new_checker),'acl_checker_sha256':sha(new_checker)}
        source_id='memory-vault' if registration_handoff else 'fixture'
        registry=base/'registry.json';registry.write_text(json.dumps({'schema_version':'1.0','sources':{source_id:entry}}),encoding='utf8');acl(base,True)
        env=os.environ.copy();env.pop('ORION_CONTROL_TOKEN',None)
        env.update({'ORION_CONTROL_HOME':str(home),'ORION_CONTROL_TOKEN_FILE':str(tokenfile),'ORION_CONTROL_BIND':'127.0.0.1','ORION_CONTROL_PORT':'18796',
                    'ORION_WORKER_HOME':str(work),'ORION_WORKER_INPUT_ROOT':str(work/'inputs'),'ORION_WORKER_MIN_FREE_DISK_GB':'100',
                    'ORION_KNOWLEDGE_JOBS_ROOT':str(private),'ORION_MEMORY_REFRESH_REGISTRY':str(registry),'ORION_KNOWLEDGE_ACL_CHECKER_SHA256':sha(new_checker)})
        def api(topic,params):
            body={'params':params,'actor':'memory-refresh-isolated-acceptance'}
            req=urllib.request.Request('http://127.0.0.1:18796/api/services/orion/'+topic,data=json.dumps(body).encode(),headers={'Authorization':'Bearer '+api_token,'Content-Type':'application/json'},method='POST')
            with urllib.request.urlopen(req,timeout=30) as response:data=json.load(response)
            if not data.get('ok'):raise RuntimeError('API topic failed')
            return data['result']
        with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as probe:probe.bind(('127.0.0.1',18796))
        with (base/'stdout.log').open('w') as stdout,(base/'stderr.log').open('w') as stderr:
            process=subprocess.Popen([sys.executable,str(root/'control-api/orion_control_api.py')],cwd=root,env=env,stdout=stdout,stderr=stderr)
            try:
                for _ in range(40):
                    if process.poll() is not None:raise RuntimeError('isolated API exited')
                    try:
                        with urllib.request.urlopen('http://127.0.0.1:18796/api/health',timeout=1):break
                    except OSError:time.sleep(.5)
                else:raise RuntimeError('isolated API unavailable')
                params={'source_id':source_id,'registry_sha256':sha(registry),'bundle_sha256':sha(bundle),'timeout_sec':120}
                job=api('workers.submit',{'job_type':'knowledge.memory_refresh','params':params});jid=job['job_id']
                for _ in range(150):
                    status=api('workers.status',{'job_id':jid,'log_limit':100})
                    if status['status'] not in ('queued','running'):break
                    time.sleep(1)
                if status['status']!='succeeded':raise RuntimeError('fixture job failed: '+json.dumps({'status':status.get('status'),'error':status.get('error')}))
                if status.get('job_id')!=jid or status.get('job_type')!='knowledge.memory_refresh' or status.get('params')!=params:raise ValueError('worker status identity mismatch')
                out=private/jid/'out';receipt=json.loads((out/'verification.json').read_text())
                if receipt.get('verified') is not True or receipt.get('registered') is not False or receipt.get('note_count')!=1 or receipt.get('counts',{}).get('excluded_sensitive_name')!=1 or sha(out/'knowledge.sqlite')!=receipt['index_sha256'] or sha(out/'stage/manifest.json')!=receipt['stage_manifest_sha256']:raise ValueError('fixture receipt mismatch')
                artifacts=status.get('artifacts',[])
                for name in ('knowledge.sqlite','verification.json'):
                    entries=[entry for entry in artifacts if entry.get('name')==name]
                    if len(entries)!=1 or entries[0].get('sha256')!=sha(out/name):raise ValueError('worker artifact mismatch: '+name)
                fetched=api('workers.artifacts',{'job_id':jid,'fetch':'verification.json'}).get('fetch',{})
                raw=base64.b64decode(fetched.get('base64',''),validate=True)
                if fetched.get('sha256')!=sha(out/'verification.json') or raw!=(out/'verification.json').read_bytes():raise ValueError('worker receipt fetch mismatch')
                db=sqlite3.connect((out/'knowledge.sqlite').as_uri()+'?mode=ro',uri=True)
                try:
                    rows=db.execute('SELECT text FROM notes').fetchall()
                    if len(rows)!=1 or 'bounded Orion memory fixture' not in rows[0][0]:raise ValueError('fixture text missing')
                finally:db.close()
                # Exercise the packaged reader against this typed job's real index.
                # The fixture root is isolated; production CLI uses its fixed root.
                sys.path.insert(0,str(query_bundle))
                from query_typed_memory import query_job
                found=query_job(private,{'job_id':jid,'action':'search','sha256':receipt['index_sha256'],'terms':['bounded'],'limit':2})
                if len(found['results'])!=1 or found['job_id']!=jid:raise ValueError('typed query result mismatch')
                page=query_job(private,{'job_id':jid,'action':'read','sha256':receipt['index_sha256'],'id':found['results'][0]['id'],'offset':0,'limit':1000})
                if 'bounded Orion memory fixture' not in page['body']:raise ValueError('typed query page mismatch')
                acl(private/jid,True)
                result={'isolated':True,'job_type':'knowledge.memory_refresh','status':status['status'],'notes':receipt['note_count'],
                        'sensitive_name_skipped':1,'source_text_verified':True,'typed_search_and_read_verified':True,'artifact_receipt_verified':True,'private_acl_verified':True,'production_deployed':False}
                if handoff:
                    # A distinct random job-shaped directory is used solely by an
                    # isolated Mac HOME to test the production reader path.
                    production_root=Path('C:/Users/Isaia/AppData/Local/SecondBrainOrion/private/jobs').resolve(strict=True)
                    acl(production_root);mirror_id=jid if registration_handoff else 'wrk_'+uuid.uuid4().hex;mirror=production_root/mirror_id
                    try:
                        if registration_handoff:
                            sys.path.insert(0,str(publisher))
                            from publish_memory_refresh import publish
                            published=publish(private,production_root,checker,jid,sha(registry),sha(bundle))
                            if published.get('published') is not True or published.get('already_present') is not False or published.get('index_sha256')!=receipt['index_sha256']:raise ValueError('fixture publication mismatch')
                            retry=publish(private,production_root,checker,jid,sha(registry),sha(bundle))
                            if retry.get('already_present') is not True:raise ValueError('fixture publication retry mismatch')
                            try:publish(private,production_root,checker,jid,'0'*64,sha(bundle))
                            except ValueError:pass
                            else:raise ValueError('fixture publication accepted wrong pin')
                            extra=mirror/'unexpected.txt';extra.write_text('fixture conflict')
                            try:
                                try:publish(private,production_root,checker,jid,sha(registry),sha(bundle))
                                except ValueError:pass
                                else:raise ValueError('fixture publication accepted changed destination')
                            finally:extra.unlink()
                        else:
                            mirror.mkdir();mirror_out=mirror/'out'
                            mirror_out.mkdir();shutil.copyfile(out/'knowledge.sqlite',mirror_out/'knowledge.sqlite')
                        mirror_out=mirror/'out'
                        acl(mirror,True)
                        if sha(mirror_out/'knowledge.sqlite')!=receipt['index_sha256']:raise ValueError('fixture copy mismatch')
                    except BaseException:
                        # A published directory is never removed without its
                        # separately verified fixture manifest.
                        raise
                    result['handoff_fixture']={'job_id':mirror_id,'sha256':receipt['index_sha256'],'stage_manifest_sha256':receipt['stage_manifest_sha256'],
                      'verification_sha256':sha(out/'verification.json'),'registry_sha256':sha(registry),'bundle_sha256':sha(bundle),'indexed_at':receipt['indexed_at']}
                    if registration_handoff:
                        result['publisher_verified']=True
                        result['handoff_fixture']['files']={p.relative_to(mirror).as_posix():sha(p) for p in mirror.rglob('*') if p.is_file()}
                        result['handoff_fixture']['directories']=sorted(p.relative_to(mirror).as_posix() for p in mirror.rglob('*') if p.is_dir())
                print(json.dumps(result),flush=True)
                if registration_handoff:
                    signal=queue.Queue(maxsize=1)
                    threading.Thread(target=lambda:signal.put(sys.stdin.readline().strip()),daemon=True).start()
                    try:released=signal.get(timeout=120)
                    except queue.Empty:raise RuntimeError('fixture handoff timed out')
                    if released!='release':raise RuntimeError('fixture handoff not released')
            finally:
                process.terminate()
                try:process.wait(timeout=10)
                except subprocess.TimeoutExpired:process.kill();process.wait(timeout=10)


if __name__=='__main__':main()
