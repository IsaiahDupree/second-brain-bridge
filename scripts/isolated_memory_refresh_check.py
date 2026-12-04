#!/usr/bin/env python3
"""Run one real two-file typed memory-refresh fixture on Orion.

Uses a private local reader and an authenticated loopback reverse tunnel.
No live owner vault is read, and Orion's production service is untouched.
"""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid


def ps(program,timeout=30):
    encoded=base64.b64encode(program.encode('utf-16le')).decode()
    return subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=8','orion','powershell','-NoProfile','-EncodedCommand',encoded],capture_output=True,text=True,timeout=timeout)


def main():
    if len(sys.argv)>2 or (len(sys.argv)==2 and sys.argv[1]!='--client-handoff'):raise ValueError('unexpected argument')
    handoff=len(sys.argv)==2
    here=Path(__file__).resolve().parent;runner=here.parent/'orion/isolated_memory_refresh_acceptance.py'
    task=uuid.uuid4().hex;base=Path(tempfile.mkdtemp(prefix='orion-memory-fixture-')).resolve()
    source=base/'vault';source.mkdir(mode=0o700);(source/'note.md').write_text('# Evidence\n\nbounded Orion memory fixture\n');(source/'credentials.md').write_text('excluded filename')
    token=base/'token';token.write_text(secrets.token_hex(32),encoding='ascii');token.chmod(0o600)
    query_bundle=base/'typed-query.pyz'
    subprocess.run([sys.executable,str(here.parent/'orion/prepare_typed_memory_query.py'),'--output',str(query_bundle)],capture_output=True,text=True,timeout=10,check=True)
    query_sha=hashlib.sha256(query_bundle.read_bytes()).hexdigest()
    remote='C:/Users/Isaia/AppData/Local/SecondBrainOrion/private/knowledge-stage-v4/memory-typed-prep-20261204-a'
    remote_token=f'{remote}/fixture-token-{task}';remote_runner=f'{remote}/acceptance-{task}.py';remote_query=f'{remote}/typed-query-{task}.pyz'
    with socket.socket() as probe:probe.bind(('127.0.0.1',0));local_port=probe.getsockname()[1]
    remote_port=18562
    server=tunnel=None;remote_started=False;remote_terminal=False;mirror=None
    try:
        server=subprocess.Popen([sys.executable,str(here/'serve_vault_transfer.py'),'--root',str(source),'--token-file',str(token),'--port',str(local_port)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        for _ in range(30):
            if server.poll() is not None:raise RuntimeError('fixture source server exited')
            try:
                urllib.request.urlopen(f'http://127.0.0.1:{local_port}/',timeout=.5)
            except urllib.error.HTTPError as error:
                if error.code==403:break
            except OSError:time.sleep(.1)
        else:raise RuntimeError('fixture source server unavailable')
        batch=f'put "{token}" "/{remote_token}"\nput "{runner}" "/{remote_runner}"\nput "{query_bundle}" "/{remote_query}"\n'
        uploaded=subprocess.run(['sftp','-o','BatchMode=yes','-b','-','orion'],input=batch,text=True,capture_output=True,timeout=40)
        if uploaded.returncode:raise RuntimeError('fixture upload failed')
        tunnel=subprocess.Popen(['ssh','-N','-T','-o','BatchMode=yes','-o','ExitOnForwardFailure=yes','-o','ServerAliveInterval=15','-R',f'127.0.0.1:{remote_port}:127.0.0.1:{local_port}','orion'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        time.sleep(1)
        if tunnel.poll() is not None:raise RuntimeError('fixture tunnel could not start')
        digest=hashlib.sha256(runner.read_bytes()).hexdigest()
        program=f'''$ErrorActionPreference='Stop'
$root='C:/orion/releases/orion-control-plane-everreach-native-20261127'
$base='{remote}'
$runner='{remote_runner}'
$token='{remote_token}'
$query='{remote_query}'
$checker=Join-Path $root 'workers/check_private_acl.ps1'
foreach($item in @($runner,$token,$query)){{$a=& $checker -Path $item | ConvertFrom-Json;if($a.private_allowlist_pass -ne $true){{throw 'fixture ACL rejected'}}}}
if((Get-FileHash $runner -Algorithm SHA256).Hash.ToLower() -ne '{digest}'){{throw 'runner hash mismatch'}}
$credential=(Get-Content $token -Raw).Trim()
$request=Invoke-RestMethod -Uri 'http://127.0.0.1:{remote_port}/list?path=&offset=0&limit=2' -Headers @{{Authorization=('Bearer '+$credential)}}
if($request.total -ne 2){{throw 'fixture transfer check failed'}}
& 'C:/Users/Isaia/AppData/Local/Programs/Python/Python311/python.exe' $runner (Join-Path $base 'extension') (Join-Path $base 'memory-refresh.pyz') $token {remote_port} $query '{query_sha}' {'--client-handoff' if handoff else ''}
exit $LASTEXITCODE'''
        remote_started=True
        result=ps(program,timeout=300);remote_terminal=result.returncode!=255
        if result.returncode:raise RuntimeError('isolated Orion acceptance failed: '+result.stderr[-1800:])
        lines=[line for line in result.stdout.splitlines() if line.strip().startswith('{')]
        receipt=json.loads(lines[-1]);mirror=receipt.get('handoff_fixture')
        if receipt.get('status')!='succeeded' or receipt.get('production_deployed') is not False:raise ValueError('invalid acceptance receipt')
        if handoff:
            if not isinstance(mirror,dict) or not re.fullmatch(r'wrk_[a-f0-9]{32}',mirror.get('job_id','')) or not re.fullmatch(r'[a-f0-9]{64}',mirror.get('sha256','')):raise ValueError('invalid handoff fixture')
            home=base/'isolated-home';registration=home/'Library/Application Support/SecondBrainBridge/orion-snapshots';registration.mkdir(parents=True,mode=0o700)
            for p in (home,home/'Library',home/'Library/Application Support',registration.parent,registration):p.chmod(0o700)
            record={'format':'typed-memory-refresh-v1','source_id':'memory-vault-live','note_count':1,'coverage':'selected_text_notes_not_atomic_full_vault',**mirror}
            path=registration/'memory-vault-live-typed-remote.json';path.write_text(json.dumps(record));path.chmod(0o600)
            source="""import {searchOrionMemory,readOrionMemory} from './agent/orion-memory-search.mjs';
const found=await searchOrionMemory(['bounded'],2);if(found.results.length!==1)throw Error('fixture not found');
const page=await readOrionMemory(found.results[0].note_id,{limit:1000});if(!page.body.includes('bounded Orion memory fixture'))throw Error('fixture body missing');
console.log(JSON.stringify({typed_client_search:true,typed_client_read:true}));"""
            env=os.environ.copy();env['HOME']=str(home)
            verified=subprocess.run(['node','--input-type=module','-e',source],cwd=here.parent,env=env,capture_output=True,text=True,timeout=75,check=True)
            receipt['client_handoff']=json.loads(verified.stdout)
            record['job_id']='../../invalid';path.write_text(json.dumps(record));path.chmod(0o600)
            rejected=subprocess.run(['node','--input-type=module','-e',source],cwd=here.parent,env=env,capture_output=True,text=True,timeout=10)
            if rejected.returncode==0 or 'Invalid typed memory registration' not in rejected.stderr:raise ValueError('invalid typed registration was not rejected')
            receipt['client_handoff']['invalid_registration_rejected']=True
            del receipt['handoff_fixture']
        print(json.dumps(receipt),flush=True)
    finally:
        # An SSH transport failure may leave a remote job alive. Preserve its
        # source, token and tunnel for reconciliation instead of interrupting it.
        if not remote_started or remote_terminal:
            if mirror and re.fullmatch(r'wrk_[a-f0-9]{32}',mirror.get('job_id','')) and re.fullmatch(r'[a-f0-9]{64}',mirror.get('sha256','')):
                target='C:/Users/Isaia/AppData/Local/SecondBrainOrion/private/jobs/'+mirror['job_id'];digest=mirror['sha256']
                remove=ps(f"$ErrorActionPreference='Stop';$p='{target}';$o=Join-Path $p 'out';$f=Join-Path $o 'knowledge.sqlite';foreach($x in @($p,$o,$f)){{if((Get-Item -LiteralPath $x -Force).Attributes -band [IO.FileAttributes]::ReparsePoint){{throw 'fixture link'}}}};if((Get-ChildItem -LiteralPath $p -Force).Count -ne 1 -or (Get-ChildItem -LiteralPath $o -Force).Count -ne 1 -or (Get-FileHash $f -Algorithm SHA256).Hash.ToLower() -ne '{digest}'){{throw 'fixture changed'}};Remove-Item -LiteralPath $p -Recurse -Force",timeout=20)
                if remove.returncode:print('Orion handoff fixture cleanup requires inspection.',file=sys.stderr)
            if tunnel and tunnel.poll() is None:tunnel.terminate();tunnel.wait(timeout=10)
            if server and server.poll() is None:server.terminate();server.wait(timeout=10)
            cleanup=ps(f"$ErrorActionPreference='Stop';Remove-Item -LiteralPath '{remote_token}','{remote_runner}','{remote_query}' -ErrorAction SilentlyContinue",timeout=20)
            if cleanup.returncode:print('Remote fixture cleanup requires inspection.',file=sys.stderr)
            shutil.rmtree(base)
        else:
            print(json.dumps({'remote_state':'unknown','fixture_directory':str(base),'remote_runner':remote_runner,'source_server_pid':server.pid if server else None,'tunnel_pid':tunnel.pid if tunnel else None}),file=sys.stderr,flush=True)


if __name__=='__main__':main()
