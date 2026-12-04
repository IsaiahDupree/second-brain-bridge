#!/usr/bin/env python3
"""Run one authenticated, isolated Orion memory refresh and register it.

Without arguments this reads only the owner's mounted memory vault. The
explicit --fixture mode uses a temporary two-file source and temporary client
home, and never modifies the production registration.
"""
import base64
import hashlib
import json
import os
from pathlib import Path
import queue
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid

from isolated_memory_refresh_check import ps


def port():
    with socket.socket() as sock:sock.bind(('127.0.0.1',0));return sock.getsockname()[1]


def main():
    if sys.argv[1:] not in ([],['--fixture']):raise ValueError('only --fixture is supported')
    fixture=sys.argv[1:]==['--fixture'];here=Path(__file__).resolve().parent;repo=here.parent
    task=uuid.uuid4().hex;base=Path(tempfile.mkdtemp(prefix='orion-memory-task-')).resolve()
    if fixture:
        source=base/'vault';source.mkdir(mode=0o700);(source/'note.md').write_text('# Evidence\n\nbounded Orion memory fixture\n');(source/'credentials.md').write_text('excluded')
    else:
        source=Path('/Volumes/My Passport/memory-vault')
        if not os.path.ismount('/Volumes/My Passport') or not source.is_dir() or source.is_symlink() or source.resolve(strict=True)!=source or (Path.home()/'.memory/vault').resolve(strict=True)!=source:
            raise RuntimeError('the registered memory volume is unavailable or changed')
    token=base/'token';token.write_text(secrets.token_hex(32));token.chmod(0o600)
    query=base/'query.pyz';publisher=base/'publisher.pyz'
    for script,out in [('prepare_typed_memory_query.py',query),('prepare_memory_refresh_publisher.py',publisher)]:
        subprocess.run([sys.executable,str(repo/'orion'/script),'--output',str(out)],capture_output=True,text=True,timeout=10,check=True)
    runner=repo/'orion/task_memory_refresh.py';digest=hashlib.sha256(runner.read_bytes()).hexdigest()
    qsha=hashlib.sha256(query.read_bytes()).hexdigest();psha=hashlib.sha256(publisher.read_bytes()).hexdigest()
    remote='C:/Users/Isaia/AppData/Local/SecondBrainOrion/private/knowledge-stage-v4/memory-typed-prep-20261204-a'
    rt=f'{remote}/task-token-{task}';rr=f'{remote}/task-runner-{task}.py';rq=f'{remote}/task-query-{task}.pyz';rp=f'{remote}/task-publisher-{task}.pyz'
    source_port=port();api_port=port();remote_port=18564
    server=tunnel=process=None;started=False;terminal=False;ready=None;registration_written=False;verified_ok=False
    try:
        server=subprocess.Popen([sys.executable,str(here/'serve_vault_transfer.py'),'--root',str(source),'--token-file',str(token),'--port',str(source_port)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        for _ in range(30):
            if server.poll() is not None:raise RuntimeError('source server exited')
            try:urllib.request.urlopen(f'http://127.0.0.1:{source_port}/',timeout=.5)
            except urllib.error.HTTPError as error:
                if error.code==403:break
            except OSError:time.sleep(.1)
        else:raise RuntimeError('source server unavailable')
        batch=f'put "{token}" "/{rt}"\nput "{runner}" "/{rr}"\nput "{query}" "/{rq}"\nput "{publisher}" "/{rp}"\n'
        transfer=subprocess.run(['sftp','-o','BatchMode=yes','-b','-','orion'],input=batch,capture_output=True,text=True,timeout=40)
        if transfer.returncode:raise RuntimeError('task upload failed')
        tunnel=subprocess.Popen(['ssh','-N','-T','-o','BatchMode=yes','-o','ExitOnForwardFailure=yes','-o','ServerAliveInterval=15',
                                 '-R',f'127.0.0.1:{remote_port}:127.0.0.1:{source_port}','-L',f'127.0.0.1:{api_port}:127.0.0.1:18796','orion'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        time.sleep(1)
        if tunnel.poll() is not None:raise RuntimeError('task tunnel unavailable')
        program=f"""$ErrorActionPreference='Stop';$ProgressPreference='SilentlyContinue';$root='C:/orion/releases/orion-control-plane-everreach-native-20261127';$base='{remote}';$runner='{rr}';$token='{rt}';$query='{rq}';$publisher='{rp}';$checker=Join-Path $root 'workers/check_private_acl.ps1';
foreach($item in @($runner,$token,$query,$publisher)){{if(-not ((& $checker -Path $item|ConvertFrom-Json).private_allowlist_pass)){{throw 'task ACL'}}}};
if((Get-FileHash $runner -Algorithm SHA256).Hash.ToLower() -ne '{digest}'){{throw 'runner hash'}};
& 'C:/Users/Isaia/AppData/Local/Programs/Python/Python311/python.exe' $runner (Join-Path $base 'extension') (Join-Path $base 'memory-refresh.pyz') $token {remote_port} $query '{qsha}' $publisher '{psha}';exit $LASTEXITCODE"""
        encoded=base64.b64encode(program.encode('utf-16le')).decode('ascii')
        process=subprocess.Popen(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=8','orion','powershell','-NoProfile','-NonInteractive','-EncodedCommand',encoded],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,bufsize=1)
        started=True;lines=queue.Queue();errors=[]
        def read_lines():
            for line in process.stdout:lines.put(line)
            lines.put(None)
        def read_errors():
            for line in process.stderr:errors.append(line[-1000:])
        threading.Thread(target=read_lines,daemon=True).start();threading.Thread(target=read_errors,daemon=True).start()
        while True:
            try:line=lines.get(timeout=15)
            except queue.Empty:
                print(json.dumps({'event':'waiting_for_worker_observation'}),flush=True);continue
            if line is None:raise RuntimeError('Orion task ended before publication: '+''.join(errors)[-1600:])
            try:event=json.loads(line)
            except ValueError:continue
            if event.get('event')=='ready':ready=event;break
            if event.get('event') in ('submitted','working','observation_retry'):print(json.dumps(event),flush=True)
        if not re.fullmatch(r'wrk_[a-f0-9]{32}',ready.get('job_id','')) or any(not re.fullmatch(r'[a-f0-9]{64}',ready.get(k,'')) for k in ('registry_sha256','bundle_sha256','index_sha256','stage_manifest_sha256','verification_sha256','sample_id')):raise ValueError('invalid task result')
        home=base/'isolated-home' if fixture else Path.home()
        if fixture:
            registration=home/'Library/Application Support/SecondBrainBridge/orion-snapshots';registration.mkdir(parents=True,mode=0o700)
            for p in (home,home/'Library',home/'Library/Application Support',registration.parent,registration):p.chmod(0o700)
        env=os.environ.copy();env.update({'HOME':str(home),'TASK_API_PORT':str(api_port),'TASK_TOKEN_FILE':str(token),'TASK_JOB':ready['job_id'],'TASK_REGISTRY':ready['registry_sha256'],'TASK_BUNDLE':ready['bundle_sha256'],'TASK_SAMPLE':ready['sample_id']})
        registration_check="""import json,os,sys,urllib.request
sys.path.insert(0,'scripts');from register_typed_memory_index import register
token=open(os.environ['TASK_TOKEN_FILE']).read()
def call(topic,params):
 req=urllib.request.Request('http://127.0.0.1:'+os.environ['TASK_API_PORT']+'/api/services/orion/'+topic,data=json.dumps({'params':params}).encode(),headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'},method='POST')
 with urllib.request.urlopen(req,timeout=30) as response: result=json.load(response)
 if result.get('ok') is not True:raise RuntimeError('task API rejected request')
 return result['result']
print(json.dumps(register(os.environ['TASK_JOB'],os.environ['TASK_REGISTRY'],os.environ['TASK_BUNDLE'],api_call=call)))"""
        checked=subprocess.run([sys.executable,'-c',registration_check],cwd=repo,env=env,capture_output=True,text=True,timeout=180)
        if checked.returncode:raise RuntimeError('registration failed: '+checked.stderr[-1600:])
        registration_written=True
        client="""import {searchOrionMemory,readOrionMemory} from './agent/orion-memory-search.mjs';
const x=await searchOrionMemory(['memory'],2);if(x.status!=='available')throw Error('search unavailable');
const p=await readOrionMemory(process.env.TASK_SAMPLE,{limit:1000});if(p.id!==process.env.TASK_SAMPLE||p.read_mode!=='orion_snapshot')throw Error('page mismatch');
console.log(JSON.stringify({search:true,read:true,indexed_at:x.indexed_at,note_count:x.note_count}));"""
        verified=subprocess.run(['node','--input-type=module','-e',client],cwd=repo,env=env,capture_output=True,text=True,timeout=75)
        if verified.returncode:raise RuntimeError('registered client check failed: '+verified.stderr[-1200:])
        verified_ok=True
        print(json.dumps({'event':'registered','fixture':fixture,'job_id':ready['job_id'],'note_count':ready['note_count'],'indexed_at':ready['indexed_at'],
                          'counts':ready['counts'],'client':json.loads(verified.stdout)}),flush=True)
    finally:
        if process and process.poll() is None and ready is not None:
            try:process.stdin.write(('registered' if verified_ok else 'retain')+'\n');process.stdin.flush();process.wait(timeout=30);terminal=process.returncode!=255
            except (OSError,subprocess.TimeoutExpired):pass
        elif process and process.poll() is not None:terminal=process.returncode!=255
        if not started or terminal:
            issues=[]
            if process and process.returncode not in (None,0):issues.append('Orion task retained or exited unsuccessfully')
            if fixture and ready:
                target='C:/Users/Isaia/AppData/Local/SecondBrainOrion/private/jobs/'+ready['job_id'];index=ready['index_sha256'];manifest=ready['stage_manifest_sha256'];receipt=ready['verification_sha256']
                cleanup=f"""$ErrorActionPreference='Stop';$p='{target}';$o=Join-Path $p 'out';$s=Join-Path $o 'stage';$i=Join-Path $o 'knowledge.sqlite';$m=Join-Path $s 'manifest.json';$v=Join-Path $o 'verification.json';foreach($x in @($p,$o,$s,$i,$m,$v)){{if((Get-Item -LiteralPath $x -Force).Attributes -band [IO.FileAttributes]::ReparsePoint){{throw 'fixture link'}}}};if((Get-ChildItem -LiteralPath $p -Force).Count -ne 1 -or (Get-ChildItem -LiteralPath $o -Force).Count -ne 3 -or (Get-ChildItem -LiteralPath $s -Force).Count -ne 1 -or (Get-FileHash $i -Algorithm SHA256).Hash.ToLower() -ne '{index}' -or (Get-FileHash $m -Algorithm SHA256).Hash.ToLower() -ne '{manifest}' -or (Get-FileHash $v -Algorithm SHA256).Hash.ToLower() -ne '{receipt}'){{throw 'fixture changed'}};Remove-Item -LiteralPath $p -Recurse -Force"""
                if ps(cleanup,timeout=30).returncode:issues.append('fixture artifact cleanup')
            if tunnel and tunnel.poll() is None:tunnel.terminate();tunnel.wait(timeout=10)
            if server and server.poll() is None:server.terminate();server.wait(timeout=10)
            if ps(f"$ErrorActionPreference='Stop';Remove-Item -LiteralPath '{rt}','{rr}','{rq}','{rp}' -ErrorAction SilentlyContinue",timeout=20).returncode:issues.append('Orion task files')
            shutil.rmtree(base)
            if issues:raise RuntimeError('task cleanup requires inspection: '+', '.join(issues))
        else:
            print(json.dumps({'event':'remote_state_unknown','fixture_directory':str(base),'remote_runner':rr,'source_server_pid':server.pid if server else None,'tunnel_pid':tunnel.pid if tunnel else None,'registration_written':registration_written}),file=sys.stderr,flush=True)


if __name__=='__main__':main()
