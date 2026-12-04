#!/usr/bin/env python3
"""Build and add a dated memory graph layer without replacing existing notes."""
import base64
import ctypes
import datetime
import hashlib
import json
import os
from pathlib import Path
import queue
import re
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import uuid

from isolated_memory_refresh_check import ps


def private_dir(path):
    s=path.lstat()
    if not stat.S_ISDIR(s.st_mode) or path.is_symlink() or s.st_uid!=os.getuid() or s.st_mode&0o077:raise ValueError('unsafe private directory')


def registration(path):
    s=path.lstat()
    if not stat.S_ISREG(s.st_mode) or path.is_symlink() or s.st_uid!=os.getuid() or s.st_mode&0o077 or s.st_size>8192:raise ValueError('unsafe memory registration')
    r=json.loads(path.read_text())
    if r.get('format')!='typed-memory-refresh-v1' or not re.fullmatch(r'wrk_[a-f0-9]{32}',r.get('job_id','')) or not re.fullmatch(r'[a-f0-9]{64}',r.get('sha256','')) or type(r.get('note_count')) is not int:raise ValueError('invalid memory registration')
    return r


def rename_exclusive(source,target):
    if sys.platform!='darwin':raise RuntimeError('atomic exclusive rename requires macOS')
    libc=ctypes.CDLL(None,use_errno=True);fn=libc.renamex_np;fn.argtypes=[ctypes.c_char_p,ctypes.c_char_p,ctypes.c_uint];fn.restype=ctypes.c_int
    if fn(os.fsencode(source),os.fsencode(target),4)!=0:
        code=ctypes.get_errno();raise OSError(code,os.strerror(code),str(target))


def main():
    if sys.argv[1:] not in ([],['--fixture']):raise ValueError('only --fixture is supported')
    fixture=sys.argv[1:]==['--fixture'];here=Path(__file__).resolve().parent;repo=here.parent
    app=Path.home()/'Library/Application Support/SecondBrainBridge';parent=app/'projections';private_dir(app);private_dir(parent)
    regfile=app/'orion-snapshots/memory-vault-live-typed-remote.json';reg=registration(regfile)
    base_archive=parent/'Obsidian-20261130-overview-v4.tar.gz';s=base_archive.lstat()
    if not stat.S_ISREG(s.st_mode) or base_archive.is_symlink() or s.st_uid!=os.getuid() or s.st_mode&0o077 or not 0<s.st_size<=64*1024*1024:raise ValueError('unsafe base archive')
    base_sha=hashlib.sha256(base_archive.read_bytes()).hexdigest()
    stage=Path(tempfile.mkdtemp(prefix='.memory-graph-task-',dir=parent)).resolve();task=uuid.uuid4().hex
    token=stage/'token';token.write_text(secrets.token_hex(32));token.chmod(0o600)
    builder=stage/'builder.pyz'
    subprocess.run([sys.executable,str(repo/'orion/prepare_memory_graph_job.py'),'--output',str(builder),'--base-sha256',base_sha,'--memory-sha256',reg['sha256']],capture_output=True,text=True,timeout=10,check=True)
    builder_sha=hashlib.sha256(builder.read_bytes()).hexdigest();runner=repo/'orion/task_memory_graph.py';runner_sha=hashlib.sha256(runner.read_bytes()).hexdigest()
    remote='C:/Users/Isaia/AppData/Local/SecondBrainOrion/private/knowledge-stage-v4/memory-typed-prep-20261204-a'
    rr=f'{remote}/graph-runner-{task}.py';rb=f'{remote}/graph-builder-{task}.pyz';rt=f'{remote}/graph-token-{task}';ra=f'{remote}/graph-base-{task}.tar.gz'
    process=None;started=False;terminal=False;ready=None;installed=False
    try:
        batch=f'put "{runner}" "/{rr}"\nput "{builder}" "/{rb}"\nput "{token}" "/{rt}"\nput "{base_archive}" "/{ra}"\n'
        sent=subprocess.run(['sftp','-o','BatchMode=yes','-b','-','orion'],input=batch,capture_output=True,text=True,timeout=120)
        if sent.returncode:raise RuntimeError('graph task transfer failed')
        program=f"""$ErrorActionPreference='Stop';$ProgressPreference='SilentlyContinue';$r='{rr}';$b='{rb}';$t='{rt}';$a='{ra}';$c='C:/orion/releases/orion-control-plane-everreach-native-20261127/workers/check_private_acl.ps1';
if((Get-FileHash $c -Algorithm SHA256).Hash.ToLower() -ne '89d3f3eb1fc188b8f0458abf73a9546ba6451e1e24f9de27f091762a5738ff5a' -or (Get-FileHash $r -Algorithm SHA256).Hash.ToLower() -ne '{runner_sha}' -or (Get-FileHash $b -Algorithm SHA256).Hash.ToLower() -ne '{builder_sha}'){{throw 'task pin'}};
foreach($x in @($r,$b,$t,$a)){{if(-not ((& $c -Path $x|ConvertFrom-Json).private_allowlist_pass)){{throw 'task ACL'}}}};
& 'C:/Users/Isaia/AppData/Local/Programs/Python/Python311/python.exe' $r $a '{base_sha}' '{reg['job_id']}' '{reg['sha256']}' $b '{builder_sha}' $t;exit $LASTEXITCODE"""
        encoded=base64.b64encode(program.encode('utf-16le')).decode('ascii')
        process=subprocess.Popen(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=5','orion','powershell','-NoProfile','-NonInteractive','-EncodedCommand',encoded],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,bufsize=1)
        started=True;lines=queue.Queue();errors=[]
        def read_lines():
            for line in process.stdout:lines.put(line)
            lines.put(None)
        def read_errors():
            for line in process.stderr:errors.append(line[-1000:])
        threading.Thread(target=read_lines,daemon=True).start();threading.Thread(target=read_errors,daemon=True).start()
        while True:
            try:line=lines.get(timeout=15)
            except queue.Empty:print(json.dumps({'event':'waiting_for_worker_observation'}),flush=True);continue
            if line is None:raise RuntimeError('Orion graph task ended before artifact: '+''.join(errors)[-1600:])
            try:event=json.loads(line)
            except ValueError:continue
            if event.get('event')=='ready':ready=event;break
            if event.get('event') in ('submitted','working'):print(json.dumps(event),flush=True)
        job=ready.get('job_id');run=ready.get('run_dir','');coverage=ready.get('coverage',{})
        if not re.fullmatch(r'wrk_[a-f0-9]{32}',job or '') or not re.fullmatch(r'C:\\Users\\Isaia\\AppData\\Local\\SecondBrainOrion\\private\\knowledge-stage-v4\\memory-graph-[a-z0-9_]+',run):raise ValueError('unsafe graph artifact identity')
        indexed=datetime.datetime.fromisoformat(reg['indexed_at'].replace('Z','+00:00')).astimezone(datetime.timezone.utc).strftime('%Y%m%d-%H%M%S')
        prefix='Second Brain Projection/Memory Snapshot '+indexed
        if (coverage.get('format')!='memory-graph-overlay-v1' or coverage.get('prefix')!=prefix or coverage.get('memory_index_sha256')!=reg['sha256']
                or coverage.get('base_sha256')!=base_sha or coverage.get('indexed_at')!=reg['indexed_at'] or not re.fullmatch(r'[a-f0-9]{64}',coverage.get('overlay_sha256',''))
                or type(coverage.get('overlay_files')) is not int or coverage['counts']['memory_nodes']!=reg['note_count']
                or coverage['overlay_files']!=coverage['counts']['memory_nodes']+coverage['counts']['folder_hubs']+1
                or type(ready.get('artifact_bytes')) is not int or not 0<ready['artifact_bytes']<=64*1024*1024):raise ValueError('graph coverage mismatch')
        remote_file='/'+run.replace('\\','/')+'/private/'+job+'/out/memory-graph-overlay.tar.gz';archive=stage/'overlay.tar.gz'
        fetched=subprocess.run(['sftp','-o','BatchMode=yes','-b','-','orion'],input=f'get "{remote_file}" "{archive}"\n',capture_output=True,text=True,timeout=180)
        if fetched.returncode:raise RuntimeError('graph artifact transfer failed')
        if archive.stat().st_size!=ready['artifact_bytes'] or hashlib.sha256(archive.read_bytes()).hexdigest()!=coverage['overlay_sha256']:raise ValueError('graph transfer hash mismatch')
        sys.path.insert(0,str(repo/'orion'));from extract_vault_stage import extract
        extracted=extract(archive,stage/'extracted',coverage['overlay_sha256'])
        if extracted['notes']!=coverage['overlay_files'] or extracted['staging_manifest_sha256']!=coverage['manifest_sha256']:raise ValueError('graph extraction mismatch')
        if registration(regfile)!=reg:raise ValueError('active memory registration changed during graph build')
        if fixture:
            vault=stage/'fixture-vault';vault.mkdir(mode=0o700);(vault/'Second Brain Projection').mkdir(mode=0o700)
        else:vault=parent/'Obsidian-20261130-overview-v4';private_dir(vault)
        dest_parent=vault/'Second Brain Projection';info=dest_parent.lstat()
        if not stat.S_ISDIR(info.st_mode) or dest_parent.is_symlink() or info.st_uid!=os.getuid():raise ValueError('unsafe graph destination')
        src=stage/'extracted'/prefix;target=vault/prefix
        if not src.is_dir() or src.is_symlink():raise ValueError('missing staged graph layer')
        rename_exclusive(src,target);installed=True
        print(json.dumps({'event':'installed','fixture':fixture,'job_id':job,'vault':str(vault),'prefix':prefix,'indexed_at':coverage['indexed_at'],
                          'counts':coverage['counts'],'overlay_files':coverage['overlay_files']}),flush=True)
    finally:
        if process and process.poll() is None and ready is not None:
            try:process.stdin.write(('installed' if installed else 'retain')+'\n');process.stdin.flush();process.wait(timeout=30);terminal=process.returncode!=255
            except (OSError,subprocess.TimeoutExpired):pass
        elif process and process.poll() is not None:terminal=process.returncode!=255
        if not started or terminal:
            issues=[]
            if process and process.returncode not in (None,0):issues.append('Orion graph task retained or failed')
            if ps(f"$ErrorActionPreference='Stop';Remove-Item -LiteralPath '{rr}','{rb}','{rt}','{ra}' -ErrorAction SilentlyContinue",timeout=30).returncode:issues.append('Orion temporary files')
            shutil.rmtree(stage)
            if issues:raise RuntimeError('graph cleanup requires inspection: '+', '.join(issues))
        else:
            print(json.dumps({'event':'remote_state_unknown','stage':str(stage),'remote_runner':rr,'installed':installed}),file=sys.stderr,flush=True)


if __name__=='__main__':main()
