#!/usr/bin/env python3
"""Run one private memory refresh on an isolated Orion worker queue.

The caller provides a short-lived authenticated loopback source. The shared
worker and its queue are not restarted. The run is retained on failure or if
registration cannot be acknowledged; a successful acknowledged run cleans up
only its own private work directory after the worker is terminal.
"""
import base64
import hashlib
import json
import os
from pathlib import Path
import queue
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

OLD=Path('C:/orion/releases/orion-control-plane-everreach-native-20261127')
PRIVATE=Path('C:/Users/Isaia/AppData/Local/SecondBrainOrion/private')
CHECKER_SHA='89d3f3eb1fc188b8f0458abf73a9546ba6451e1e24f9de27f091762a5738ff5a'
BUNDLE_SHA='7246ea764a6588a289e2ca4f24d7623aecdb648d58edf9a8468c55864163620f'


def sha(path):
    digest=hashlib.sha256()
    with path.open('rb') as stream:
        for data in iter(lambda:stream.read(1024*1024),b''):digest.update(data)
    return digest.hexdigest()


def main():
    if sys.platform!='win32' or len(sys.argv)!=9:raise ValueError('invalid Orion task arguments')
    extension,bundle,token=(Path(x).resolve(strict=True) for x in sys.argv[1:4]);port=int(sys.argv[4])
    query=Path(sys.argv[5]).resolve(strict=True);query_sha=sys.argv[6]
    publisher=Path(sys.argv[7]).resolve(strict=True);publisher_sha=sys.argv[8]
    if not 1024<=port<=65535 or any(len(x)!=64 or any(c not in '0123456789abcdef' for c in x) for x in (query_sha,publisher_sha)):
        raise ValueError('invalid task pins')
    old=OLD.resolve(strict=True);parent=(PRIVATE/'knowledge-stage-v4').resolve(strict=True);jobs=(PRIVATE/'jobs').resolve(strict=True)
    expected=json.loads((extension/'manifest.json').read_text())
    if expected.get('deployed') is not False or expected.get('job_type')!='knowledge.memory_refresh' or set(expected.get('files',{}))!={'orion_workers.py','orion-worker-job.schema.json','memory_refresh_worker.py'}:raise ValueError('invalid extension')
    if sha(old/'workers/orion_workers.py')!=expected['input_worker_sha256'] or sha(old/'shared/orion-worker-job.schema.json')!=expected['input_schema_sha256']:raise ValueError('retained runtime changed')
    if any(sha(extension/name)!=digest for name,digest in expected['files'].items()) or sha(bundle)!=BUNDLE_SHA or sha(query)!=query_sha or sha(publisher)!=publisher_sha:raise ValueError('task artifact changed')
    checker=old/'workers/check_private_acl.ps1'
    if sha(checker)!=CHECKER_SHA:raise ValueError('ACL checker changed')
    def acl(path,recurse=False):
        shell=Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
        args=[str(shell),'-NoProfile','-NonInteractive','-File',str(checker),'-Path',str(path)]
        if recurse:args.append('-Recurse')
        result=subprocess.run(args,capture_output=True,text=True,timeout=180,check=True)
        if json.loads(result.stdout).get('private_allowlist_pass') is not True:raise ValueError('private ACL rejected')
    for path in (parent,jobs,extension,bundle,token,query,publisher):acl(path,recurse=path==extension)
    if token.stat().st_size!=64 or any(c not in '0123456789abcdef' for c in token.read_text('ascii')):raise ValueError('invalid source token')
    os.environ['ORION_CONTROL_HOME']='C:/orion/control';sys.path.insert(0,str(old))
    from shared.receipt import append_receipt,build_receipt,utc_now
    cid='cmd_'+uuid.uuid4().hex;started=utc_now();params={'source_id':'memory-vault','bundle_sha256':BUNDLE_SHA}
    append_receipt(build_receipt('orion-control','task.memory_refresh','running',command_id=cid,actor='second-brain-operator',params=params,started_at=started))
    base=Path(tempfile.mkdtemp(prefix='memory-task-',dir=parent)).resolve();process=None;terminal=False;ack=False;jid=None
    try:
        acl(base);root=base/'runtime';root.mkdir()
        for name in ('control-api','workers','shared','modeling','host-agent'):
            shutil.copytree(old/name,root/name,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        for source,dest in [('orion_workers.py','workers/orion_workers.py'),('orion-worker-job.schema.json','shared/orion-worker-job.schema.json'),('memory_refresh_worker.py','workers/memory_refresh_worker.py')]:
            shutil.copy2(extension/source,root/dest)
            if sha(root/dest)!=expected['files'][source]:raise ValueError('copied extension changed')
        home=base/'control';home.mkdir();work=base/'work';(work/'jobs').mkdir(parents=True);(work/'inputs').mkdir();private=base/'private';private.mkdir()
        api_token=token.read_text('ascii');tokenfile=home/'token';tokenfile.write_text(api_token,encoding='ascii')
        new_checker=root/'workers/check_private_acl.ps1';python=Path(sys.executable).resolve(strict=True)
        entry={'bundle_path':str(bundle),'bundle_sha256':sha(bundle),'python_path':str(python),'python_sha256':sha(python),'token_path':str(token),'port':port,
               'handler_sha256':sha(root/'workers/memory_refresh_worker.py'),'acl_checker_path':str(new_checker),'acl_checker_sha256':sha(new_checker)}
        registry=base/'registry.json';registry.write_text(json.dumps({'schema_version':'1.0','sources':{'memory-vault':entry}}),encoding='utf8');acl(base,True)
        env=os.environ.copy();env.pop('ORION_CONTROL_TOKEN',None)
        env.update({'ORION_CONTROL_HOME':str(home),'ORION_CONTROL_TOKEN_FILE':str(tokenfile),'ORION_CONTROL_BIND':'127.0.0.1','ORION_CONTROL_PORT':'18796',
                    'ORION_WORKER_HOME':str(work),'ORION_WORKER_INPUT_ROOT':str(work/'inputs'),'ORION_WORKER_MIN_FREE_DISK_GB':'100',
                    'ORION_KNOWLEDGE_JOBS_ROOT':str(private),'ORION_MEMORY_REFRESH_REGISTRY':str(registry),'ORION_KNOWLEDGE_ACL_CHECKER_SHA256':sha(new_checker)})
        def api(topic,values):
            request=urllib.request.Request('http://127.0.0.1:18796/api/services/orion/'+topic,data=json.dumps({'params':values,'actor':'second-brain-memory-task'}).encode(),headers={'Authorization':'Bearer '+api_token,'Content-Type':'application/json'},method='POST')
            with urllib.request.urlopen(request,timeout=30) as response:data=json.load(response)
            if data.get('ok') is not True:raise RuntimeError('isolated worker API rejected request')
            return data['result']
        with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as probe:probe.bind(('127.0.0.1',18796))
        with (base/'stdout.log').open('w') as stdout,(base/'stderr.log').open('w') as stderr:
            process=subprocess.Popen([sys.executable,str(root/'control-api/orion_control_api.py')],cwd=root,env=env,stdout=stdout,stderr=stderr)
            for _ in range(40):
                if process.poll() is not None:raise RuntimeError('isolated API exited')
                try:
                    with urllib.request.urlopen('http://127.0.0.1:18796/api/health',timeout=1):break
                except OSError:time.sleep(.5)
            else:raise RuntimeError('isolated API unavailable')
            jobparams={'source_id':'memory-vault','registry_sha256':sha(registry),'bundle_sha256':sha(bundle),'timeout_sec':1800}
            submitted=api('workers.submit',{'job_type':'knowledge.memory_refresh','params':jobparams});jid=submitted['job_id']
            print(json.dumps({'event':'submitted','job_id':jid,'run_dir':str(base)}),flush=True)
            last_notice=0
            while True:
                if process.poll() is not None:raise RuntimeError('isolated API stopped while job state was unknown')
                try:state=api('workers.status',{'job_id':jid,'log_limit':10})
                except (OSError,ValueError):
                    if time.monotonic()-last_notice>30:print(json.dumps({'event':'observation_retry','job_id':jid}),flush=True);last_notice=time.monotonic()
                    time.sleep(2);continue
                if state.get('status') not in ('queued','running'):
                    terminal=True;break
                if time.monotonic()-last_notice>30:print(json.dumps({'event':'working','job_id':jid,'status':state.get('status')}),flush=True);last_notice=time.monotonic()
                time.sleep(2)
            if state.get('status')!='succeeded' or state.get('job_id')!=jid or state.get('params')!=jobparams:raise RuntimeError('typed refresh did not succeed')
            out=private/jid/'out';receipt=json.loads((out/'verification.json').read_text())
            if receipt.get('verified') is not True or receipt.get('registered') is not False or type(receipt.get('note_count')) is not int or receipt['note_count']<1:raise ValueError('invalid refresh receipt')
            records=[x for x in state.get('artifacts',[]) if x.get('name')=='verification.json']
            fetched=api('workers.artifacts',{'job_id':jid,'fetch':'verification.json'}).get('fetch',{})
            raw=base64.b64decode(fetched.get('base64',''),validate=True)
            if len(records)!=1 or records[0].get('sha256')!=sha(out/'verification.json') or fetched.get('sha256')!=records[0]['sha256'] or raw!=(out/'verification.json').read_bytes():raise ValueError('worker artifact receipt mismatch')
            db=sqlite3.connect((out/'knowledge.sqlite').as_uri()+'?mode=ro',uri=True)
            try:row=db.execute('SELECT rel FROM notes ORDER BY rel LIMIT 1').fetchone()
            finally:db.close()
            if not row or not row[0].endswith('.md'):raise ValueError('index has no source note')
            sys.path.insert(0,str(query));from query_typed_memory import query_job
            page=query_job(private,{'job_id':jid,'action':'read','sha256':receipt['index_sha256'],'id':row[0][:-3],'offset':0,'limit':1000})
            if page.get('id')!=row[0][:-3] or page.get('note_count')!=receipt['note_count']:raise ValueError('indexed note read failed')
            sys.path.insert(0,str(publisher));from publish_memory_refresh import publish
            published=publish(private,jobs,checker,jid,sha(registry),sha(bundle))
            if published.get('published') is not True or published.get('index_sha256')!=receipt['index_sha256']:raise ValueError('publication failed')
            print(json.dumps({'event':'ready','job_id':jid,'run_dir':str(base),'registry_sha256':sha(registry),'bundle_sha256':sha(bundle),
                              'index_sha256':receipt['index_sha256'],'indexed_at':receipt['indexed_at'],'note_count':receipt['note_count'],
                              'stage_manifest_sha256':receipt['stage_manifest_sha256'],'verification_sha256':sha(out/'verification.json'),
                              'sample_id':row[0][:-3],'counts':receipt['counts']}),flush=True)
            signal=queue.Queue(maxsize=1);threading.Thread(target=lambda:signal.put(sys.stdin.readline().strip()),daemon=True).start()
            try:ack=signal.get(timeout=300)=='registered'
            except queue.Empty:ack=False
            if not ack:raise RuntimeError('registration not acknowledged; run retained')
            append_receipt(build_receipt('orion-control','task.memory_refresh','success',command_id=cid,actor='second-brain-operator',params=params,started_at=started,completed_at=utc_now(),result={'job_id':jid,'index_sha256':receipt['index_sha256'],'note_count':receipt['note_count']}))
    except BaseException as error:
        append_receipt(build_receipt('orion-control','task.memory_refresh','failed',command_id=cid,actor='second-brain-operator',params=params,started_at=started,completed_at=utc_now(),error=type(error).__name__,result={'job_id':jid,'run_dir':str(base),'terminal':terminal}))
        raise
    finally:
        if process and (terminal or jid is None):
            process.terminate()
            try:process.wait(timeout=10)
            except subprocess.TimeoutExpired:process.kill();process.wait(timeout=10)
        if ack and terminal:shutil.rmtree(base)


if __name__=='__main__':main()
