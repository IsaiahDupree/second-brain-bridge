#!/usr/bin/env python3
"""Test real typed registration against a disposable authenticated Orion API.

The only source is a task-owned fixture. A temporary Orion job-shaped copy and
an isolated Mac HOME permit the actual registration and search clients to run;
the production worker, client registration, and original vault are untouched.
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
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0)); return sock.getsockname()[1]


def main():
    here=Path(__file__).resolve().parent;repo=here.parent;task=uuid.uuid4().hex
    base=Path(tempfile.mkdtemp(prefix='orion-registration-fixture-')).resolve()
    source=base/'vault';source.mkdir(mode=0o700);(source/'note.md').write_text('# Evidence\n\nbounded Orion memory fixture\n');(source/'credentials.md').write_text('excluded')
    token=base/'token';token.write_text(secrets.token_hex(32));token.chmod(0o600)
    bundle=base/'query.pyz';subprocess.run([sys.executable,str(repo/'orion/prepare_typed_memory_query.py'),'--output',str(bundle)],check=True,capture_output=True,text=True,timeout=10)
    publisher=base/'publisher.pyz';subprocess.run([sys.executable,str(repo/'orion/prepare_memory_refresh_publisher.py'),'--output',str(publisher)],check=True,capture_output=True,text=True,timeout=10)
    publisher_sha=hashlib.sha256(publisher.read_bytes()).hexdigest()
    runner=repo/'orion/isolated_memory_refresh_acceptance.py';digest=hashlib.sha256(runner.read_bytes()).hexdigest();query_sha=hashlib.sha256(bundle.read_bytes()).hexdigest()
    remote='C:/Users/Isaia/AppData/Local/SecondBrainOrion/private/knowledge-stage-v4/memory-typed-prep-20261204-a'
    rt=f'{remote}/registration-token-{task}';rr=f'{remote}/registration-runner-{task}.py';rq=f'{remote}/registration-query-{task}.pyz';rp=f'{remote}/registration-publisher-{task}.pyz'
    source_port=port();api_port=port();remote_port=18563
    server=tunnel=process=None;terminal=False;started=False;mirror=None;validated_mirror=False
    try:
        server=subprocess.Popen([sys.executable,str(here/'serve_vault_transfer.py'),'--root',str(source),'--token-file',str(token),'--port',str(source_port)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        for _ in range(30):
            if server.poll() is not None:raise RuntimeError('fixture source exited')
            try:urllib.request.urlopen(f'http://127.0.0.1:{source_port}/',timeout=.5)
            except urllib.error.HTTPError as error:
                if error.code==403:break
            except OSError:time.sleep(.1)
        else:raise RuntimeError('fixture source unavailable')
        batch=f'put "{token}" "/{rt}"\nput "{runner}" "/{rr}"\nput "{bundle}" "/{rq}"\nput "{publisher}" "/{rp}"\n'
        transfer=subprocess.run(['sftp','-o','BatchMode=yes','-b','-','orion'],input=batch,capture_output=True,text=True,timeout=40)
        if transfer.returncode:raise RuntimeError('fixture upload failed')
        tunnel=subprocess.Popen(['ssh','-N','-T','-o','BatchMode=yes','-o','ExitOnForwardFailure=yes','-o','ServerAliveInterval=15',
                                 '-R',f'127.0.0.1:{remote_port}:127.0.0.1:{source_port}','-L',f'127.0.0.1:{api_port}:127.0.0.1:18796','orion'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        time.sleep(1)
        if tunnel.poll() is not None:raise RuntimeError('fixture tunnel unavailable')
        program=f"""$ErrorActionPreference='Stop';$ProgressPreference='SilentlyContinue';$root='C:/orion/releases/orion-control-plane-everreach-native-20261127';$base='{remote}';$runner='{rr}';$token='{rt}';$query='{rq}';$publisher='{rp}';$checker=Join-Path $root 'workers/check_private_acl.ps1';
foreach($item in @($runner,$token,$query,$publisher)){{if(-not ((& $checker -Path $item|ConvertFrom-Json).private_allowlist_pass)){{throw 'fixture ACL'}}}};
if((Get-FileHash $runner -Algorithm SHA256).Hash.ToLower() -ne '{digest}'){{throw 'runner hash'}};
& 'C:/Users/Isaia/AppData/Local/Programs/Python/Python311/python.exe' $runner (Join-Path $base 'extension') (Join-Path $base 'memory-refresh.pyz') $token {remote_port} $query '{query_sha}' --registration-handoff $publisher '{publisher_sha}';exit $LASTEXITCODE"""
        encoded=base64.b64encode(program.encode('utf-16le')).decode('ascii')
        process=subprocess.Popen(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=8','orion','powershell','-NoProfile','-NonInteractive','-EncodedCommand',encoded],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,bufsize=1)
        started=True;lines=queue.Queue();errors=[]
        def read_lines():
            for line in process.stdout:lines.put(line)
            lines.put(None)
        def read_errors():
            for line in process.stderr:errors.append(line[-1000:])
        threading.Thread(target=read_lines,daemon=True).start();threading.Thread(target=read_errors,daemon=True).start()
        deadline=time.monotonic()+100
        while time.monotonic()<deadline:
            try:line=lines.get(timeout=1)
            except queue.Empty:continue
            if line is None:raise RuntimeError('isolated Orion queue ended before handoff: '+''.join(errors)[-1000:])
            try:receipt=json.loads(line)
            except ValueError:continue
            if receipt.get('status')=='succeeded':mirror=receipt.get('handoff_fixture');break
        else:raise TimeoutError('isolated Orion queue state remains unknown')
        if not isinstance(mirror,dict) or not re.fullmatch(r'wrk_[a-f0-9]{32}',mirror.get('job_id','')):raise ValueError('invalid fixture identity')
        files=mirror.get('files')
        if not isinstance(files,dict) or not files or any(not re.fullmatch(r'[A-Za-z0-9_./-]+',k) or '..' in k.split('/') or not re.fullmatch(r'[a-f0-9]{64}',v) for k,v in files.items()):raise ValueError('invalid fixture manifest')
        directories=mirror.get('directories')
        if not isinstance(directories,list) or any(not re.fullmatch(r'[A-Za-z0-9_./-]+',p) or '..' in p.split('/') for p in directories):raise ValueError('invalid fixture directories')
        validated_mirror=True
        home=base/'isolated-home';registration=home/'Library/Application Support/SecondBrainBridge/orion-snapshots';registration.mkdir(parents=True,mode=0o700)
        for p in (home,home/'Library',home/'Library/Application Support',registration.parent,registration):p.chmod(0o700)
        env=os.environ.copy();env.update({'HOME':str(home),'FIXTURE_API_PORT':str(api_port),'FIXTURE_TOKEN_FILE':str(token),'FIXTURE_JOB':mirror['job_id'],'FIXTURE_REGISTRY':mirror['registry_sha256'],'FIXTURE_BUNDLE':mirror['bundle_sha256']})
        check="""import json,os,sys,urllib.request
sys.path.insert(0,'scripts')
from register_typed_memory_index import register
token=open(os.environ['FIXTURE_TOKEN_FILE']).read()
def call(topic,params):
 request=urllib.request.Request('http://127.0.0.1:'+os.environ['FIXTURE_API_PORT']+'/api/services/orion/'+topic,data=json.dumps({'params':params}).encode(),headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'},method='POST')
 with urllib.request.urlopen(request,timeout=30) as response: result=json.load(response)
 if result.get('ok') is not True: raise RuntimeError('fixture API rejected request')
 return result['result']
args=(os.environ['FIXTURE_JOB'],os.environ['FIXTURE_REGISTRY'],os.environ['FIXTURE_BUNDLE'])
first=register(*args,api_call=call);second=register(*args,api_call=call)
if not first['registered'] or first['already_present'] or not second['already_present']: raise ValueError('registration idempotency')
try: register(args[0],'0'*64,args[2],api_call=call)
except ValueError: pass
else: raise ValueError('wrong pin accepted')
print(json.dumps({'registered':True,'idempotent':True,'wrong_pin_rejected':True}))"""
        verified=subprocess.run([sys.executable,'-c',check],cwd=repo,env=env,capture_output=True,text=True,timeout=90)
        if verified.returncode:raise RuntimeError('registration integration failed: '+verified.stderr[-1500:])
        client="""import {searchOrionMemory,readOrionMemory} from './agent/orion-memory-search.mjs';
const x=await searchOrionMemory(['bounded'],2);if(x.results.length!==1)throw Error('fixture missing');
const p=await readOrionMemory(x.results[0].note_id,{limit:1000});if(!p.body.includes('bounded Orion memory fixture'))throw Error('page missing');
console.log(JSON.stringify({search:true,read:true}));"""
        checked=subprocess.run(['node','--input-type=module','-e',client],cwd=repo,env=env,capture_output=True,text=True,timeout=75)
        if checked.returncode:raise RuntimeError('registered client failed: '+checked.stderr[-1000:])
        print(json.dumps({'isolated':True,'real_typed_job':True,'worker_artifact_verified':receipt.get('artifact_receipt_verified'),'publisher_verified':receipt.get('publisher_verified'),
                          'registration':json.loads(verified.stdout),'client':json.loads(checked.stdout),'production_registration_changed':False}),flush=True)
    finally:
        if process and process.poll() is None and mirror is not None:
            try:process.stdin.write('release\n');process.stdin.flush();process.wait(timeout=20);terminal=process.returncode!=255
            except (OSError,subprocess.TimeoutExpired):pass
        elif process and process.poll() is not None:terminal=process.returncode!=255
        if not started or terminal:
            cleanup_issues=[]
            if process and process.returncode not in (None,0):cleanup_issues.append('isolated Orion runner exited unsuccessfully')
            if mirror and validated_mirror:
                target='C:/Users/Isaia/AppData/Local/SecondBrainOrion/private/jobs/'+mirror['job_id']
                encoded=base64.b64encode(json.dumps({'files':mirror['files'],'directories':mirror['directories']}).encode()).decode()
                cleanup=f"""$ErrorActionPreference='Stop';$p='{target}';$expected=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{encoded}'))|ConvertFrom-Json;$all=@(Get-ChildItem -LiteralPath $p -Force -Recurse);foreach($x in (@((Get-Item -LiteralPath $p -Force))+$all)){{if($x.Attributes -band [IO.FileAttributes]::ReparsePoint){{throw 'fixture link'}}}};$files=@($all|Where-Object {{-not $_.PSIsContainer}});$dirs=@($all|Where-Object {{$_.PSIsContainer}});if($files.Count -ne @($expected.files.PSObject.Properties).Count -or $dirs.Count -ne @($expected.directories).Count){{throw 'fixture count'}};foreach($d in $expected.directories){{if(-not (Test-Path -LiteralPath (Join-Path $p $d) -PathType Container)){{throw 'fixture directory changed'}}}};foreach($item in $expected.files.PSObject.Properties){{$f=Join-Path $p $item.Name;if((Get-FileHash -LiteralPath $f -Algorithm SHA256).Hash.ToLower() -ne $item.Value){{throw 'fixture changed'}}}};Remove-Item -LiteralPath $p -Recurse -Force"""
                if ps(cleanup,timeout=20).returncode:cleanup_issues.append('Orion registration fixture')
            elif mirror:
                cleanup_issues.append('unverified Orion registration fixture')
            if tunnel and tunnel.poll() is None:tunnel.terminate();tunnel.wait(timeout=10)
            if server and server.poll() is None:server.terminate();server.wait(timeout=10)
            if ps(f"$ErrorActionPreference='Stop';Remove-Item -LiteralPath '{rt}','{rr}','{rq}','{rp}' -ErrorAction SilentlyContinue",timeout=20).returncode:cleanup_issues.append('Orion temporary files')
            shutil.rmtree(base)
            if cleanup_issues:raise RuntimeError('Cleanup requires inspection: '+', '.join(cleanup_issues))
        else:
            print(json.dumps({'remote_state':'unknown','fixture_directory':str(base),'remote_runner':rr,'source_server_pid':server.pid if server else None,'tunnel_pid':tunnel.pid if tunnel else None}),file=sys.stderr,flush=True)


if __name__=='__main__':main()
