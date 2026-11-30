#!/usr/bin/env python3
"""Register a verified staged-and-indexed Orion coding batch for local search."""
import argparse
import base64
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from import_orion_snapshot import call, private_dir

JOB=re.compile(r'job_[a-f0-9]{32}\Z');HEX=re.compile(r'[a-f0-9]{64}\Z')
BASE='/mnt/c/Users/Isaia/AppData/Local/SecondBrainOrion/private/claude-indexing-20261127/'
WINDOWS='C:\\Users\\Isaia\\AppData\\Local\\SecondBrainOrion\\private\\claude-indexing-20261127'
CHECKER='C:\\orion\\releases\\orion-control-plane-everreach-native-20261127\\workers\\check_private_acl.ps1'
CHECKER_HASH='89d3f3eb1fc188b8f0458abf73a9546ba6451e1e24f9de27f091762a5738ff5a'
STAGE_BUNDLES={'repository-stage-e48fbc5b6d1a.pyz':'e48fbc5b6d1a9f03c02e2918cf75c7dfbcd5220bb2d8f953abdee68c11758e9b',
               'repository-stage-8e7a05f7aee2.pyz':'8e7a05f7aee2967fb97ec367270128308f55529f543cf88a0781204ba332d66f',
               'repository-stage-85fa3d3b731e.pyz':'85fa3d3b731e182f07b7cf130d914e47ca4472a2c2d3e8e02c69c16785fda7a4'}
BUILDER_HASH='a896a94ab221ff817c02aff3cfaedb5ebbf2b6438fbc733e2330fff314473cbf'
QUERY_HASH='6bc819fd6e7769c6ddd0e5ccbf3d6e530f11ab60630ac23ae92551f431823c0c'


def completed(job):
    if not JOB.fullmatch(job):raise ValueError('invalid job id')
    result=call('agents.status',{'job_id':job})
    if result.get('job_id')!=job or result.get('status')!='completed' or result.get('exit_code')!=0:raise ValueError('job has not completed successfully')
    return result,json.loads(result['stdout_tail'])


def powershell(script,stdin=None):
    encoded=base64.b64encode(script.encode('utf-16le')).decode('ascii')
    result=subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=3','orion','powershell','-NoProfile','-NonInteractive','-EncodedCommand',encoded],
                          input=stdin,capture_output=True,text=True,timeout=180)
    if result.returncode:raise RuntimeError('Orion verification failed')
    return json.loads(result.stdout)


def register(batch,stage_job,index_job):
    if type(batch) is not int or not 0<=batch<=100000:raise ValueError('invalid batch')
    stage_state,stage=completed(stage_job);index_state,index=completed(index_job)
    command=stage_state.get('command')
    if not isinstance(command,list) or len(command)!=10 or not isinstance(command[1],str) or not command[1].startswith(BASE):raise ValueError('stage command mismatch')
    bundle=command[1][len(BASE):];stage_hash=STAGE_BUNDLES.get(bundle)
    if not stage_hash:raise ValueError('stage bundle is not approved')
    source=BASE+f'repository-batch{batch}-{stage_hash[:8]}';output=BASE+f'repository-index-batch{batch}/knowledge.sqlite'
    if command[:7]!=['python3',BASE+bundle,'--source','/mnt/c/Users/Isaia/Documents/Coding','--destination',source,'--start'] or command[7]!=str(batch) or command[8]!='--max-projects':raise ValueError('stage command mismatch')
    count=int(command[9])
    total=stage.get('total_projects')
    if not 1<=count<=50 or type(total) is not int or not batch<total<=100000 or stage.get('start_index')!=batch or stage.get('next_index')!=(batch+count if batch+count<total else None) or not HEX.fullmatch(stage.get('manifest_sha256','')) or not HEX.fullmatch(stage.get('project_inventory_sha256','')):raise ValueError('stage receipt mismatch')
    expected=['python3',BASE+'repository-build-index-v1.py','--source',source+'/notes','--output',output,'--source-id',f'orion-repos-{batch}']
    if index_state.get('command')!=expected or index.get('source_id')!=f'orion-repos-{batch}' or index.get('format')!='orion-fts-v1' or int(index.get('note_count','0'))!=stage.get('counts',{}).get('included_files') or not HEX.fullmatch(index.get('manifest_sha256','')):raise ValueError('index receipt mismatch')
    parent=Path.home()/'Library/Application Support/SecondBrainBridge/orion-snapshots';private_dir(parent)
    first=parent/'orion-repos-0-remote.json';private_dir(first.parent)
    if first.is_symlink() or not first.is_file() or first.stat().st_uid!=os.getuid() or first.stat().st_mode&0o077:raise ValueError('unsafe first registration')
    if json.loads(first.read_text())['source_project_inventory_sha256']!=stage['project_inventory_sha256']:raise ValueError('project list changed; reconcile before registration')
    # Only validated numeric batch and fixed hashes are interpolated into this command.
    ps=f"""$ErrorActionPreference='Stop';$ProgressPreference='SilentlyContinue';$p='{WINDOWS}';$c='{CHECKER}';$s=Join-Path $p 'repository-batch{batch}-{stage_hash[:8]}';$d=Join-Path $p 'repository-index-batch{batch}';$f=Join-Path $d 'knowledge.sqlite';$h=Join-Path $p '{bundle}';$b=Join-Path $p 'repository-build-index-v1.py';$q=Join-Path $p 'repository-query-6bc819fd6e77.pyz';if((Get-FileHash $c -Algorithm SHA256).Hash.ToLower() -ne '{CHECKER_HASH}' -or (Get-FileHash $h -Algorithm SHA256).Hash.ToLower() -ne '{stage_hash}' -or (Get-FileHash $b -Algorithm SHA256).Hash.ToLower() -ne '{BUILDER_HASH}' -or (Get-FileHash $q -Algorithm SHA256).Hash.ToLower() -ne '{QUERY_HASH}'){{throw 'pin mismatch'}};if((Get-FileHash (Join-Path $s 'manifest.json') -Algorithm SHA256).Hash.ToLower() -ne '{stage['manifest_sha256']}'){{throw 'stage mismatch'}};foreach($x in @($s,$d)){{if(-not ((& $c -Path $x -Recurse|ConvertFrom-Json).private_allowlist_pass)){{throw 'ACL'}}}};$i=Get-Item $f;[pscustomobject]@{{sha256=(Get-FileHash $f -Algorithm SHA256).Hash.ToLower();bytes=$i.Length;private_allowlist_pass=$true}}|ConvertTo-Json -Compress"""
    artifact=powershell(ps)
    if artifact.get('private_allowlist_pass') is not True or not HEX.fullmatch(artifact.get('sha256','')) or type(artifact.get('bytes')) is not int or not 0<artifact['bytes']<=256*1024**2:raise ValueError('invalid artifact')
    note_count=int(index['note_count'])
    query_request=json.dumps({'action':'search','batches':[{'batch':batch,'sha256':artifact['sha256'],'note_count':note_count}],'terms':['agent'],'limit':1})
    ps2=f"$ErrorActionPreference='Stop';$q='{WINDOWS}\\repository-query-6bc819fd6e77.pyz';if((Get-FileHash $q -Algorithm SHA256).Hash.ToLower() -ne '{QUERY_HASH}'){{throw 'query pin'}};$v=[Console]::In.ReadToEnd();$v | & 'C:\\Users\\Isaia\\AppData\\Local\\Programs\\Python\\Python311\\python.exe' $q;exit $LASTEXITCODE"
    checked=powershell(ps2,query_request)
    if checked.get('source_id')!='orion-repositories' or checked.get('batches')!=[{'batch':batch,'status':'available','note_count':note_count,'indexed_at':index['indexed_at']}]:raise ValueError('index query verification failed')
    record={'source_id':f'orion-repos-{batch}','job_id':index_job,'stage_job_id':stage_job,'sha256':artifact['sha256'],'bytes':artifact['bytes'],'note_count':note_count,'indexed_at':index['indexed_at'],'coverage':'filtered_orion_coding_batch_snapshot','source_project_inventory_sha256':stage['project_inventory_sha256'],'stage_manifest_sha256':stage['manifest_sha256'],'start_index':batch,'next_index':stage['next_index'],'total_projects':stage['total_projects']}
    target=parent/f'orion-repos-{batch}-remote.json'
    fd,tmp=tempfile.mkstemp(prefix='.repository-registration-',dir=parent)
    try:
        with os.fdopen(fd,'w') as f:json.dump(record,f);f.flush();os.fsync(f.fileno())
        try:os.link(tmp,target);already=False
        except FileExistsError:
            if target.is_symlink() or target.stat().st_uid!=os.getuid() or target.stat().st_mode&0o077 or json.loads(target.read_text())!=record:raise ValueError('existing registration differs')
            already=True
    finally:Path(tmp).unlink(missing_ok=True)
    return {'registered':True,'already_present':already,'batch':batch,'note_count':note_count}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--batch',type=int,required=True);p.add_argument('--stage-job',required=True);p.add_argument('--index-job',required=True)
    a=p.parse_args();print(json.dumps(register(a.batch,a.stage_job,a.index_job)))
