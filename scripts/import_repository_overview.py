#!/usr/bin/env python3
"""Import a completed, private Orion repository overview as a new vault."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from import_orion_snapshot import call, private_dir
from register_orion_repository_batch import BASE, WINDOWS, CHECKER, CHECKER_HASH, powershell

REPO=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(REPO/'orion'))
from extract_vault_stage import extract

JOB=re.compile(r'job_[a-f0-9]{32}\Z');HEX=re.compile(r'[a-f0-9]{64}\Z')
SOURCE=re.compile(r'repository-projection-[a-z0-9-]{1,64}\.tar\.gz\Z')
OVERVIEW=re.compile(r'repository-overview-[a-z0-9-]{1,64}\.tar\.gz\Z')
VAULT=re.compile(r'Obsidian-[0-9]{8}-overview-v[1-9][0-9]*\Z')
BUILDER='c5a9bf6519b4578a565b8974a578f297a67fbdf88da94e38f4268d432adfb918'


def state(job):
    if not JOB.fullmatch(job or ''):raise ValueError('invalid job')
    s=call('agents.status',{'job_id':job})
    if s.get('job_id')!=job or s.get('status')!='completed' or s.get('exit_code')!=0:raise ValueError('job incomplete')
    return s,json.loads(s['stdout_tail'].strip().splitlines()[-1])


def import_overview(projection_job,overview_job,name):
    if not VAULT.fullmatch(name or ''):raise ValueError('invalid destination')
    projection,pr=state(projection_job);overview,receipt=state(overview_job)
    try:
        created=datetime.fromisoformat(overview['created_at'].replace('Z','+00:00'))
        if created.tzinfo is None:raise ValueError('missing time zone')
        snapshot_date=created.astimezone(timezone.utc).date().isoformat()
    except (KeyError,TypeError,ValueError):
        raise ValueError('invalid overview timestamp')
    pc=projection.get('command');oc=overview.get('command')
    if not isinstance(pc,list) or len(pc)!=14 or pc[:2]!=['python3',BASE+'repository-projection-full-629f8620714b.pyz'] or pc[-2]!='--output' or not isinstance(pc[-1],str) or not pc[-1].startswith(BASE):raise ValueError('projection command mismatch')
    source=pc[-1][len(BASE):]
    if not SOURCE.fullmatch(source) or not HEX.fullmatch(pr.get('archive_sha256','')):raise ValueError('invalid projection')
    if (not isinstance(oc,list) or len(oc)!=8 or oc[:2]!=['python3',BASE+'repository-overview-c5a9bf6519b4.pyz'] or
        oc[2:6]!=['--source',BASE+source,'--source-sha256',pr['archive_sha256']] or oc[6]!='--output' or not isinstance(oc[7],str) or not oc[7].startswith(BASE)):
        raise ValueError('overview command mismatch')
    artifact=oc[7][len(BASE):];counts=pr.get('counts',{})
    if (not OVERVIEW.fullmatch(artifact) or not HEX.fullmatch(receipt.get('archive_sha256','')) or not HEX.fullmatch(receipt.get('manifest_sha256','')) or
        receipt.get('coverage')!='hub_only_overview_not_full_graph' or receipt.get('repository_hubs')!=counts.get('repository_hubs') or
        receipt.get('omitted_repository_file_notes')!=counts.get('repository_file_nodes') or type(receipt.get('overview_files')) is not int):
        raise ValueError('overview receipt mismatch')
    ps=f"""$ErrorActionPreference='Stop';$c='{CHECKER}';$d='{WINDOWS}';if((Get-FileHash $c -Algorithm SHA256).Hash.ToLower() -ne '{CHECKER_HASH}'){{throw 'checker'}};$checks=@{{'repository-overview-c5a9bf6519b4.pyz'='{BUILDER}';'{source}'='{pr['archive_sha256']}';'{artifact}'='{receipt['archive_sha256']}'}};foreach($n in $checks.Keys){{$p=Join-Path $d $n;if((Get-FileHash $p -Algorithm SHA256).Hash.ToLower() -ne $checks[$n] -or -not ((& $c -Path $p|ConvertFrom-Json).private_allowlist_pass)){{throw 'pin or ACL'}}}};@{{ok=$true}}|ConvertTo-Json -Compress"""
    if powershell(ps).get('ok') is not True:raise ValueError('artifact validation')
    base=Path.home()/'Library/Application Support/SecondBrainBridge';parent=base/'projections'
    private_dir(base);private_dir(parent)
    target=parent/name;archive=parent/(name+'.tar.gz')
    if target.exists() or target.is_symlink() or archive.exists() or archive.is_symlink():raise ValueError('destination already exists')
    fd,tmp=tempfile.mkstemp(prefix='.overview-fetch-',dir=parent);os.close(fd);temp=Path(tmp)
    try:
        remote='/C:/Users/Isaia/AppData/Local/SecondBrainOrion/private/claude-indexing-20261127/'+artifact
        result=subprocess.run(['sftp','-o','BatchMode=yes','-o','ConnectTimeout=10','-b','-','orion'],input=f'get "{remote}" "{temp}"\n',text=True,capture_output=True,timeout=180)
        if result.returncode:raise RuntimeError('overview transfer failed')
        if temp.stat().st_size>64*1024*1024 or hashlib.sha256(temp.read_bytes()).hexdigest()!=receipt['archive_sha256']:raise ValueError('overview transfer hash mismatch')
        os.link(temp,archive)
        result=extract(archive,target,receipt['archive_sha256'])
        if result['notes']!=receipt['overview_files'] or result['staging_manifest_sha256']!=receipt['manifest_sha256']:raise ValueError('overview extraction mismatch')
        config=target/'.obsidian';plugin=config/'plugins'/'second-brain-node-status';plugin.mkdir(mode=0o700,parents=True)
        for filename in ('main.js','manifest.json','styles.css'):
            source_path=REPO/'obsidian'/'node-status'/filename
            if source_path.is_symlink() or not source_path.is_file():raise ValueError('unsafe plugin source')
            shutil.copyfile(source_path,plugin/filename)
        (plugin/'data.json').write_text(json.dumps({'coverage':'hub_only_overview_not_full_graph','repository_file_notes':counts['repository_file_nodes'],'date':snapshot_date,'full_projection_sha256':pr['archive_sha256']}))
        (config/'community-plugins.json').write_text(json.dumps(['second-brain-node-status']))
        (config/'graph.json').write_text(json.dumps({'showTags':False,'showAttachments':False,'hideUnresolved':True,'showOrphans':True,'scale':0.14,'search':'-path:"Second Brain Projection/Memory Snapshot"'}))
        return {'vault':str(target),'archive_sha256':receipt['archive_sha256'],'notes':result['notes'],'repository_hubs':counts['repository_hubs'],'omitted_repository_file_notes':counts['repository_file_nodes']}
    finally:temp.unlink(missing_ok=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--projection-job',required=True);p.add_argument('--overview-job',required=True);p.add_argument('--name',required=True)
    a=p.parse_args();print(json.dumps(import_overview(a.projection_job,a.overview_job,a.name)))
