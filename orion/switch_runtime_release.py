#!/usr/bin/env python3
"""Switch an idle Orion scheduled API task to a prepared release, with rollback."""
from __future__ import annotations
import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import uuid
from urllib.request import Request, urlopen

OLD=Path('C:/orion/releases/orion-control-plane-riff-seek-db68b52')
NEW=Path('C:/orion/releases/orion-control-plane-secondbrain-20261127-v5')
OLD_LAUNCHER=Path('C:/orion/control/Start-RepoVideoControlApi-20261103.ps1')
NEW_LAUNCHER=NEW/'knowledge-index-launcher.ps1'
HOME=Path('C:/orion/control')
TASK='Orion-Control-API-User'

def ps(script, values):
    encoded=base64.b64encode(json.dumps(values).encode()).decode()
    program="$ErrorActionPreference='Stop'\n$v=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('"+encoded+"')) | ConvertFrom-Json\n"+script
    result = subprocess.run(['powershell','-NoProfile','-NonInteractive','-EncodedCommand',base64.b64encode(program.encode('utf-16le')).decode()],capture_output=True,text=True,timeout=60)
    if result.returncode:
        raise RuntimeError('PowerShell task operation failed: '+result.stderr[-1600:])
    return result.stdout

def call(topic):
    token=(HOME/'token').read_text().strip()
    req=Request('http://127.0.0.1:8788/api/services/orion/'+topic,data=b'{"params":{}}',headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'})
    with urlopen(req,timeout=8) as response: data=json.load(response)
    if data.get('ok') is not True: raise RuntimeError('control topic failed')
    return data['result']

def queues():
    w,m=call('workers.capabilities'),call('modeling.capabilities')
    if w.get('active_job_id') or w.get('queue_depth') or m.get('queue',{}).get('running') or m.get('queue',{}).get('queued'):
        raise RuntimeError('Orion queues are not idle')
    return set(w['job_types'])

def read_action():
    raw=ps("""$t=Get-ScheduledTask -TaskName $v.task
if($t.Actions.Count -ne 1){throw 'Expected one scheduled action'}
$a=$t.Actions[0]; @{execute=$a.Execute; arguments=$a.Arguments; working=$a.WorkingDirectory}|ConvertTo-Json -Compress""",{'task':TASK})
    return json.loads(raw)

def switch(action, from_root):
    ps("""$task=Get-ScheduledTask -TaskName $v.task
if($task.Actions.Count -ne 1){throw 'Expected one scheduled action'}
$listener=@(Get-NetTCPConnection -LocalPort 8788 -State Listen -ErrorAction SilentlyContinue)
foreach($s in $listener){$p=Get-CimInstance Win32_Process -Filter ('ProcessId='+$s.OwningProcess); if(-not ($v.allowed | Where-Object { $p.CommandLine.Contains($_) })){throw 'Listener does not match expected runtime'}}
$next=New-ScheduledTaskAction -Execute $v.action.execute -Argument $v.action.arguments -WorkingDirectory $v.action.working
Set-ScheduledTask -TaskName $v.task -Action $next | Out-Null
Stop-ScheduledTask -TaskName $v.task -ErrorAction SilentlyContinue
foreach($s in $listener){if(Get-Process -Id $s.OwningProcess -ErrorAction SilentlyContinue){Stop-Process -Id $s.OwningProcess -ErrorAction SilentlyContinue}}
Start-Sleep -Milliseconds 500
$remaining=@(Get-NetTCPConnection -LocalPort 8788 -State Listen -ErrorAction SilentlyContinue)
if($remaining.Count -ne 0){throw 'Previous listener did not stop'}
Start-ScheduledTask -TaskName $v.task -ErrorAction Stop
""",{'task':TASK,'action':action,'allowed':[str(from_root),str(OLD)] if from_root == NEW else [str(from_root)]})

def wait_for(expected, present):
    last=None
    for _ in range(180):
        time.sleep(2)
        try:
            w=call('workers.capabilities'); names=set(w['job_types'])
            if expected.issubset(names) and (('knowledge.vault_index' in names)==present): return names
        except Exception as exc: last=type(exc).__name__
    raise RuntimeError('service verification timed out: '+str(last))

def main():
    if sys.platform!='win32':raise RuntimeError('Orion Windows required')
    os.environ['ORION_CONTROL_HOME']=str(HOME)
    sys.path.insert(0,str(OLD))
    from shared.receipt import append_receipt,build_receipt,utc_now
    manifest=json.loads((NEW/'KNOWLEDGE-INDEX-PREPARED.json').read_text(encoding='utf8'))
    if manifest['old_runtime']!=str(OLD) or manifest['new_runtime']!=str(NEW) or not NEW_LAUNCHER.is_file():raise RuntimeError('prepared release mismatch')
    import hashlib
    if hashlib.sha256(NEW_LAUNCHER.read_bytes()).hexdigest()!=manifest['new_launcher_sha256']:raise RuntimeError('prepared launcher changed')
    before=queues()
    if 'knowledge.vault_index' in before:raise RuntimeError('live service already has index job')
    old_action=read_action()
    if old_action['arguments'].count(str(OLD))!=1 or old_action['arguments'].count(str(OLD_LAUNCHER))!=1:raise RuntimeError('task action does not match retained launcher')
    new_action={**old_action,'arguments':old_action['arguments'].replace(str(OLD_LAUNCHER),str(NEW_LAUNCHER)).replace(str(OLD),str(NEW)),'working':str(NEW)}
    if read_action()!=old_action:raise RuntimeError('task action changed during preparation')
    if queues()!=before:raise RuntimeError('worker registry changed during preparation')
    cid='cmd_'+uuid.uuid4().hex;started=utc_now();params={'old':str(OLD),'new':str(NEW),'task':TASK,'job_types_before':len(before)}
    append_receipt(build_receipt('orion-control','switch.knowledge_index','running',command_id=cid,actor='second-brain-operator',params=params,started_at=started))
    try:
        switch(new_action,OLD)
        names=wait_for(before,True)
        if read_action()!=new_action:raise RuntimeError('installed task action differs')
        result={**params,'command_id':cid,'job_types_after':len(names),'knowledge_registered':True,'rolled_back':False}
        append_receipt(build_receipt('orion-control','switch.knowledge_index','success',command_id=cid,actor='second-brain-operator',params=params,started_at=started,completed_at=utc_now(),result=result))
        print(json.dumps(result))
    except Exception as exc:
        rollback='not_attempted'
        try:
            action=read_action()
            if action==new_action:
                switch(old_action,NEW);wait_for(before,False);rollback='verified'
            elif action==old_action:
                wait_for(before,False);rollback='unchanged_verified'
            else: rollback='unexpected_task_action'
        except Exception as rollback_error:rollback='failed_'+type(rollback_error).__name__
        append_receipt(build_receipt('orion-control','switch.knowledge_index','failed',command_id=cid,actor='second-brain-operator',params=params,started_at=started,completed_at=utc_now(),error=type(exc).__name__,result={'rollback':rollback}))
        print(json.dumps({'switched':False,'error':type(exc).__name__,'detail':str(exc)[-1600:],'rollback':rollback}),file=sys.stderr)
        raise
if __name__=='__main__':main()
