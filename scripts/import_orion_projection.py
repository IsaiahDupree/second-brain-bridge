#!/usr/bin/env python3
"""Import a verified Orion projection artifact as a new private Obsidian vault."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys

from import_orion_snapshot import call, private_dir, HEX, JOB

REPO=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(REPO/'orion'))
from extract_vault_stage import extract


def fetch(job_id, state, name):
    entry=next((x for x in state.get('artifacts',[]) if x.get('name')==name),None)
    if not entry or not HEX.fullmatch(entry.get('sha256','')) or not 0<entry.get('bytes',0)<=8*1024*1024:
        raise ValueError('invalid artifact manifest')
    fetched=call('workers.artifacts',{'job_id':job_id,'fetch':name}).get('fetch',{})
    data=base64.b64decode(fetched.get('base64',''),validate=True)
    if fetched.get('name')!=name or fetched.get('sha256')!=entry['sha256'] or hashlib.sha256(data).hexdigest()!=entry['sha256'] or len(data)!=entry['bytes']:
        raise ValueError('artifact integrity mismatch')
    return data,entry['sha256']


def import_projection(job_id:str, registry_hash:str, builder_hash:str, name:str)->dict:
    allowed={'Obsidian-20261127-conversations-v1':('obsidian-conversations','obsidian-projection.tar'),
             'Obsidian-20261127-memory-v1':('obsidian-memory','obsidian-memory-projection.tar.gz'),
             'Obsidian-20261127-full-v1':('obsidian-full','obsidian-full-projection.tar.gz')}
    if not JOB.fullmatch(job_id) or not HEX.fullmatch(registry_hash) or not HEX.fullmatch(builder_hash) or name not in allowed:
        raise ValueError('invalid job, pins or destination')
    source_id,artifact=allowed[name]
    base=Path.home()/'Library/Application Support/SecondBrainBridge';parent=base/'projections'
    private_dir(base);private_dir(parent)
    target=parent/name;archive_path=parent/(name+('.tar.gz' if artifact.endswith('.gz') else '.tar'))
    if target.exists() or archive_path.exists():raise ValueError('destination already exists')
    state=call('workers.status',{'job_id':job_id,'log_limit':0});params=state.get('params',{})
    if state.get('status')!='succeeded' or state.get('job_type')!='knowledge.vault_index' or params.get('vault_id')!=source_id or params.get('registry_sha256')!=registry_hash or params.get('builder_sha256')!=builder_hash:
        raise ValueError('worker job identity or pins mismatch')
    coverage_data,_=fetch(job_id,state,'projection-coverage.json');coverage=json.loads(coverage_data)
    data,digest=fetch(job_id,state,artifact)
    if coverage.get('projection',{}).get('archive_sha256')!=digest:raise ValueError('projection coverage hash mismatch')
    fd=os.open(archive_path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
    result=extract(archive_path,target,digest)
    if result['staging_manifest_sha256']!=coverage['projection']['manifest_sha256'] or result['notes']!=coverage['projection_files']:
        raise ValueError('extracted projection manifest or count mismatch')
    obsidian=target/'.obsidian';obsidian.mkdir(mode=0o700)
    plugin=obsidian/'plugins'/'second-brain-node-status';plugin.mkdir(mode=0o700,parents=True)
    for filename in ('main.js','manifest.json','styles.css'):
        source=REPO/'obsidian'/'node-status'/filename
        if source.is_symlink() or not source.is_file():raise ValueError('unsafe node-status plugin source')
        shutil.copyfile(source,plugin/filename)
    (obsidian/'community-plugins.json').write_text(json.dumps(['second-brain-node-status']))
    graph={'showTags':False,'showAttachments':False,'hideUnresolved':False,'showOrphans':True,'scale':0.14}
    if source_id in ('obsidian-memory','obsidian-full'):graph.update({'search':'-path:"Second Brain Projection/Memory Snapshot"','hideUnresolved':True})
    (obsidian/'graph.json').write_text(json.dumps(graph))
    return {'vault':str(target),'archive_sha256':digest,'files':result['notes'],'counts':coverage['projection']['counts'],'conversation_counts':coverage.get('conversation_counts'),'job_id':job_id}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--job-id',required=True);p.add_argument('--registry-sha256',required=True);p.add_argument('--builder-sha256',required=True);p.add_argument('--name',required=True)
    a=p.parse_args();print(json.dumps(import_projection(a.job_id,a.registry_sha256,a.builder_sha256,a.name)))
