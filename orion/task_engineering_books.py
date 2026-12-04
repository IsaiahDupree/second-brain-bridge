#!/usr/bin/env python3
"""Index three staged engineering books in a private isolated Orion queue."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
import uuid

OLD=Path('C:/orion/releases/orion-control-plane-everreach-native-20261127')
PRIVATE=Path('C:/Users/Isaia/AppData/Local/SecondBrainOrion/private')
CHECKER_SHA='89d3f3eb1fc188b8f0458abf73a9546ba6451e1e24f9de27f091762a5738ff5a'
LABELS=('thermodynamics','thermodynamics-solutions','aircraft-propulsion')
ADDITIONAL_LABELS=('finite-element-structures','thermodynamic-cycles','gocator-matlab-test')


def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for data in iter(lambda:f.read(1024*1024),b''):h.update(data)
    return h.hexdigest()


def main():
    if sys.platform!='win32' or len(sys.argv) not in (6,7) or sys.argv[5] not in ('fixture','live'):raise ValueError('invalid book task arguments')
    source_id=sys.argv[1];builder=Path(sys.argv[2]).resolve(strict=True);builder_sha=sys.argv[3];token=Path(sys.argv[4]).resolve(strict=True);fixture=sys.argv[5]=='fixture'
    if not re.fullmatch(r'[a-f0-9]{32}',source_id) or not re.fullmatch(r'[a-f0-9]{64}',builder_sha):raise ValueError('invalid pins')
    extra_id=sys.argv[6] if len(sys.argv)==7 else None
    if extra_id is not None and (not re.fullmatch(r'[a-f0-9]{32}',extra_id) or extra_id==source_id):raise ValueError('invalid additional run')
    old=OLD.resolve(strict=True);parent=(PRIVATE/'knowledge-stage-v4').resolve(strict=True)
    agent_parent=(PRIVATE/'claude-indexing-20261127').resolve(strict=True);agent_run=agent_parent/('engineering-agents-'+source_id)
    if agent_run.resolve(strict=True)!=agent_run or agent_run.is_symlink():raise ValueError('unsafe agent source')
    runs=[(agent_run,LABELS)]
    if extra_id:
        extra_run=agent_parent/('engineering-agents-'+extra_id)
        if extra_run.resolve(strict=True)!=extra_run or extra_run.is_symlink():raise ValueError('unsafe additional agent source')
        runs.append((extra_run,ADDITIONAL_LABELS))
    checker=old/'workers/check_private_acl.ps1'
    if sha(checker)!=CHECKER_SHA or sha(builder)!=builder_sha:raise ValueError('code pin mismatch')
    def acl(path,recurse=False):
        shell=Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe';args=[str(shell),'-NoProfile','-NonInteractive','-File',str(checker),'-Path',str(path)]
        if recurse:args.append('-Recurse')
        result=subprocess.run(args,capture_output=True,text=True,timeout=180,check=True)
        if json.loads(result.stdout).get('private_allowlist_pass') is not True:raise ValueError('private ACL rejected')
    for path in (parent,agent_parent,agent_run,builder,token):acl(path,recurse=path==agent_run)
    if extra_id:acl(extra_run,True)
    if token.stat().st_size!=64 or not re.fullmatch(r'[a-f0-9]{64}',token.read_text('ascii')):raise ValueError('invalid control token')
    os.environ['ORION_CONTROL_HOME']='C:/orion/control';sys.path.insert(0,str(old))
    from shared.receipt import append_receipt,build_receipt,utc_now
    cid='cmd_'+uuid.uuid4().hex;started=utc_now();params={'source_run':source_id,'additional_source_run':extra_id,'builder_sha256':builder_sha,'fixture':fixture}
    append_receipt(build_receipt('orion-control','task.engineering_books','running',command_id=cid,actor='second-brain-operator',params=params,started_at=started))
    run=Path(tempfile.mkdtemp(prefix='engineering-book-task-',dir=parent)).resolve();process=None;terminal=False;jid=None;published=False;completed=False
    try:
        acl(run);root=run/'runtime';root.mkdir()
        for name in ('control-api','workers','shared','modeling','host-agent'):shutil.copytree(old/name,root/name,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        home=run/'control';home.mkdir();work=run/'work';(work/'jobs').mkdir(parents=True);(work/'inputs').mkdir();private=run/'private';private.mkdir();source=run/'source';source.mkdir()
        docs=[]
        for run_dir,labels in runs:
          for label in labels:
            folder=run_dir/label;meta=json.loads((folder/'SOURCE.md').read_text(encoding='utf8'));original=folder/'source.pdf'
            if not re.fullmatch(r'[a-f0-9]{64}',meta.get('sha256','')) or sha(original)!=meta['sha256'] or original.stat().st_size!=meta.get('bytes'):raise ValueError('agent document changed')
            if fixture:
                from pypdf import PdfReader,PdfWriter
                writer=PdfWriter();reader=PdfReader(str(original));writer.add_page(reader.pages[3 if label=='thermodynamics' else 0])
                staging=source/(label+'.pdf')
                with staging.open('wb') as stream:writer.write(stream)
                digest=sha(staging);dest=source/(digest+'.pdf');staging.rename(dest);original_path='C:/OrionFixture/'+label+'.pdf'
            else:
                digest=meta['sha256'];dest=source/(digest+'.pdf');shutil.copyfile(original,dest)
                if sha(dest)!=digest:raise ValueError('staged book changed')
                original_path=meta['original_path'].replace('\\','/')
            docs.append({'file':digest+'.pdf','sha256':digest,'source_path':original_path,'bytes':dest.stat().st_size})
        manifest=source/'manifest.json';manifest.write_text(json.dumps({'format':'orion-engineering-books-v1','documents':docs},sort_keys=True),encoding='utf8')
        tokenfile=home/'token';api_token=token.read_text('ascii');tokenfile.write_text(api_token,encoding='ascii')
        copied_checker=root/'workers/check_private_acl.ps1';python=Path(sys.executable).resolve(strict=True);handler=root/'workers/knowledge_worker.py'
        registry=run/'registry.json';entry={'source_root':str(source),'builder_path':str(builder),'builder_sha256':builder_sha,'python_path':str(python),'python_sha256':sha(python),
               'handler_sha256':sha(handler),'acl_checker_path':str(copied_checker),'acl_checker_sha256':sha(copied_checker)}
        registry.write_text(json.dumps({'schema_version':'1.0','vaults':{'engineering-book-pages':entry}}),encoding='utf8');acl(run,True)
        env=os.environ.copy();env.pop('ORION_CONTROL_TOKEN',None)
        env.update({'ORION_CONTROL_HOME':str(home),'ORION_CONTROL_TOKEN_FILE':str(tokenfile),'ORION_CONTROL_BIND':'127.0.0.1','ORION_CONTROL_PORT':'18798',
                    'ORION_WORKER_HOME':str(work),'ORION_WORKER_INPUT_ROOT':str(work/'inputs'),'ORION_WORKER_MIN_FREE_DISK_GB':'100',
                    'ORION_KNOWLEDGE_JOBS_ROOT':str(private),'ORION_KNOWLEDGE_INDEX_REGISTRY':str(registry),'ORION_KNOWLEDGE_ACL_CHECKER_SHA256':sha(copied_checker)})
        def api(topic,values):
            req=urllib.request.Request('http://127.0.0.1:18798/api/services/orion/'+topic,data=json.dumps({'params':values,'actor':'engineering-book-task'}).encode(),headers={'Authorization':'Bearer '+api_token,'Content-Type':'application/json'},method='POST')
            with urllib.request.urlopen(req,timeout=30) as response:data=json.load(response)
            if data.get('ok') is not True:raise RuntimeError('worker request failed')
            return data['result']
        with socket.socket() as probe:probe.bind(('127.0.0.1',18798))
        with (run/'stdout.log').open('w') as stdout,(run/'stderr.log').open('w') as stderr:
            process=subprocess.Popen([sys.executable,str(root/'control-api/orion_control_api.py')],cwd=root,env=env,stdout=stdout,stderr=stderr)
            for _ in range(40):
                if process.poll() is not None:raise RuntimeError('isolated API exited')
                try:
                    with urllib.request.urlopen('http://127.0.0.1:18798/api/health',timeout=1):break
                except OSError:time.sleep(.5)
            else:raise RuntimeError('isolated API unavailable')
            values={'vault_id':'engineering-book-pages','registry_sha256':sha(registry),'builder_sha256':builder_sha,'timeout_sec':1800}
            jid=api('workers.submit',{'job_type':'knowledge.vault_index','params':values})['job_id'];print(json.dumps({'event':'submitted','job_id':jid,'run_dir':str(run),'fixture':fixture}),flush=True)
            last=0
            while True:
                if process.poll() is not None:raise RuntimeError('isolated API stopped while state unknown')
                try:state=api('workers.status',{'job_id':jid,'log_limit':10})
                except (OSError,ValueError):time.sleep(2);continue
                if state.get('status') not in ('queued','running'):terminal=True;break
                if time.monotonic()-last>30:print(json.dumps({'event':'working','job_id':jid,'status':state.get('status')}),flush=True);last=time.monotonic()
                time.sleep(2)
            if state.get('status')!='succeeded' or state.get('job_id')!=jid or state.get('params')!=values:raise RuntimeError('book index job failed')
            out=private/jid/'out';index=out/'knowledge.sqlite';coverage=json.loads((out/'engineering-book-coverage.json').read_text())
            entries=[x for x in state.get('artifacts',[]) if x.get('name')=='knowledge.sqlite']
            if len(entries)!=1 or sha(index)!=entries[0].get('sha256') or coverage.get('index_sha256')!=entries[0]['sha256'] or coverage.get('source_manifest_sha256')!=sha(manifest):raise ValueError('book index receipt mismatch')
            db=sqlite3.connect(index.as_uri()+'?mode=ro',uri=True)
            try:
                meta=dict(db.execute('SELECT key,value FROM metadata'));count=db.execute('SELECT count(*) FROM notes').fetchone()[0]
                if db.execute('PRAGMA quick_check').fetchone()!=('ok',) or meta.get('source_id')!='engineering-book-pages' or count!=coverage['counts']['pages'] or int(meta['note_count'])!=count:raise ValueError('book index integrity')
                sample=db.execute('SELECT rel FROM notes ORDER BY rel LIMIT 1').fetchone()[0]
            finally:db.close()
            acl(private/jid,True)
            if fixture:
                expected=sum(len(labels) for _,labels in runs)
                if coverage['counts']['documents']!=expected or coverage['counts']['pages']!=expected:raise ValueError('fixture page count mismatch')
                result={'event':'complete','fixture':True,'job_id':jid,'counts':coverage['counts'],'index_integrity':True}
            else:
                target=agent_parent/('engineering-book-index-'+jid);temporary=agent_parent/('.engineering-book-index-'+uuid.uuid4().hex)
                if target.exists():raise ValueError('index destination exists')
                temporary.mkdir()
                try:
                    shutil.copyfile(index,temporary/'knowledge.sqlite');shutil.copyfile(out/'engineering-book-coverage.json',temporary/'coverage.json');shutil.copyfile(manifest,temporary/'manifest.json')
                    acl(temporary,True)
                    if sha(temporary/'knowledge.sqlite')!=coverage['index_sha256'] or sha(temporary/'manifest.json')!=coverage['source_manifest_sha256']:raise ValueError('published index changed')
                    temporary.rename(target);published=True
                finally:
                    if not published and temporary.exists():shutil.rmtree(temporary)
                result={'event':'complete','fixture':False,'job_id':jid,'published_dir':str(target),'counts':coverage['counts'],
                        'index_sha256':coverage['index_sha256'],'manifest_sha256':coverage['source_manifest_sha256'],'indexed_at':coverage['indexed_at'],'sample_page_id':sample[:-3]}
            append_receipt(build_receipt('orion-control','task.engineering_books','success',command_id=cid,actor='second-brain-operator',params=params,started_at=started,completed_at=utc_now(),result=result))
            completed=True
            print(json.dumps(result),flush=True)
    except BaseException as error:
        append_receipt(build_receipt('orion-control','task.engineering_books','failed',command_id=cid,actor='second-brain-operator',params=params,started_at=started,completed_at=utc_now(),error=type(error).__name__,result={'job_id':jid,'run_dir':str(run),'terminal':terminal}))
        raise
    finally:
        if process and (terminal or jid is None):
            process.terminate()
            try:process.wait(timeout=10)
            except subprocess.TimeoutExpired:process.kill();process.wait(timeout=10)
        if terminal and completed:shutil.rmtree(run)


if __name__=='__main__':main()
