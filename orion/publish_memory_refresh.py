#!/usr/bin/env python3
"""Publish a completed isolated memory job for the shared read-only query.

The CLI uses fixed Orion roots and a pinned Windows ACL checker. The sidecar's
job record stays in its own queue; only verified read-only artifacts are copied.
"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import uuid

from verify_live_memory_index import sha, verify

JOB = re.compile(r'wrk_[a-f0-9]{32}\Z')
HEX = re.compile(r'[a-f0-9]{64}\Z')
PRIVATE = Path('C:/Users/Isaia/AppData/Local/SecondBrainOrion/private')
SOURCE_ROOT = PRIVATE / 'memory-refresh-jobs'
DEST_ROOT = PRIVATE / 'jobs'
CHECKER = Path('C:/orion/releases/orion-control-plane-everreach-native-20261127/workers/check_private_acl.ps1')
CHECKER_SHA = '89d3f3eb1fc188b8f0458abf73a9546ba6451e1e24f9de27f091762a5738ff5a'


def real(path, directory):
    info=path.lstat()
    if (not path.is_absolute() or path.resolve(strict=True)!=path or stat.S_ISLNK(info.st_mode)
            or getattr(info,'st_file_attributes',0)&0x400
            or (not stat.S_ISDIR(info.st_mode) if directory else not stat.S_ISREG(info.st_mode))):
        raise ValueError('unsafe artifact path')
    return path


def inspect(checker, path, recurse=False):
    if sys.platform!='win32' or sha(real(checker,False))!=CHECKER_SHA:
        raise ValueError('private ACL checker pin mismatch')
    shell=Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
    args=[str(shell),'-NoProfile','-NonInteractive','-File',str(checker),'-Path',str(path)]
    if recurse:args.append('-Recurse')
    result=subprocess.run(args,capture_output=True,text=True,timeout=180,check=True)
    if json.loads(result.stdout).get('private_allowlist_pass') is not True:
        raise ValueError('private ACL rejected')


def publish(source_root, dest_root, checker, job, registry, bundle):
    if not JOB.fullmatch(job or '') or not HEX.fullmatch(registry or '') or not HEX.fullmatch(bundle or ''):
        raise ValueError('invalid job or pins')
    source_root=real(source_root,True);dest_root=real(dest_root,True)
    if source_root==dest_root or source_root in dest_root.parents or dest_root in source_root.parents:
        raise ValueError('job roots must be separate')
    source=real(source_root/job,True);out=real(source/'out',True);stage=real(out/'stage',True)
    jobfile=real(source/'job.json',False);index=real(out/'knowledge.sqlite',False)
    manifest=real(stage/'manifest.json',False);receipt_file=real(out/'verification.json',False)
    for path in (source_root,dest_root,source,out,stage,jobfile,index,manifest,receipt_file):inspect(checker,path)
    if jobfile.stat().st_size>1024*1024 or receipt_file.stat().st_size>1024*1024:raise ValueError('receipt exceeds limit')
    state=json.loads(jobfile.read_text(encoding='utf8'));params=state.get('params',{})
    if (state.get('job_id')!=job or state.get('job_type')!='knowledge.memory_refresh' or state.get('status')!='succeeded'
            or params.get('source_id')!='memory-vault' or params.get('registry_sha256')!=registry or params.get('bundle_sha256')!=bundle):
        raise ValueError('job identity, source, or pins differ')
    receipt=json.loads(receipt_file.read_text(encoding='utf8'));entries=[a for a in state.get('artifacts',[]) if a.get('name')=='knowledge.sqlite']
    if (len(entries)!=1 or receipt.get('verified') is not True or receipt.get('registered') is not False
            or receipt.get('source_id')!='memory-vault-live' or receipt.get('index_sha256')!=entries[0].get('sha256')
            or not HEX.fullmatch(receipt.get('stage_manifest_sha256','')) or receipt.get('coverage')!='selected_text_notes_not_atomic_full_vault'):
        raise ValueError('index receipt mismatch')
    receipt_sha=sha(receipt_file)
    checked=verify(index,receipt['index_sha256'],manifest,receipt['stage_manifest_sha256'])
    if any(checked[k]!=receipt.get(k) for k in ('source_id','note_count','index_sha256','stage_manifest_sha256','indexed_at','coverage','counts')):
        raise ValueError('independent index verification mismatch')
    target=dest_root/job
    result={'job_id':job,'index_sha256':receipt['index_sha256'],'stage_manifest_sha256':receipt['stage_manifest_sha256'],
            'verification_sha256':receipt_sha,'note_count':checked['note_count'],'indexed_at':checked['indexed_at'],'published':True}
    if target.exists() or target.is_symlink():
        real(target,True);existing=real(target/'out',True);existing_stage=real(existing/'stage',True)
        if ({x.name for x in target.iterdir()}!={'out'} or {x.name for x in existing.iterdir()}!={'stage','knowledge.sqlite','verification.json'}
                or {x.name for x in existing_stage.iterdir()}!={'manifest.json'}):raise ValueError('published job contains unexpected files')
        old_index=real(existing/'knowledge.sqlite',False);old_manifest=real(existing_stage/'manifest.json',False);old_receipt=real(existing/'verification.json',False)
        inspect(checker,target,True)
        if sha(old_receipt)!=receipt_sha or verify(old_index,receipt['index_sha256'],old_manifest,receipt['stage_manifest_sha256'])!=checked:
            raise ValueError('existing published job differs')
        return {**result,'already_present':True}
    temporary=Path(tempfile.mkdtemp(prefix='.memory-refresh-',dir=dest_root))
    moved=False
    try:
        (temporary/'out'/'stage').mkdir(parents=True)
        shutil.copyfile(index,temporary/'out'/'knowledge.sqlite')
        shutil.copyfile(manifest,temporary/'out'/'stage'/'manifest.json')
        shutil.copyfile(receipt_file,temporary/'out'/'verification.json')
        inspect(checker,temporary,True)
        copy=temporary/'out';confirmed=verify(copy/'knowledge.sqlite',receipt['index_sha256'],copy/'stage'/'manifest.json',receipt['stage_manifest_sha256'])
        if confirmed!=checked or sha(copy/'verification.json')!=receipt_sha:raise ValueError('published copy verification mismatch')
        # On Orion Windows, rename fails if the destination exists. The source
        # and destination are on the same private filesystem.
        if sys.platform!='win32':raise RuntimeError('publication requires Orion Windows')
        temporary.rename(target);moved=True
        return {**result,'already_present':False}
    finally:
        if not moved and temporary.exists():shutil.rmtree(temporary)


def main():
    if sys.platform!='win32':raise RuntimeError('Orion Windows required')
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--job-id',required=True);parser.add_argument('--registry-sha256',required=True);parser.add_argument('--bundle-sha256',required=True)
    args=parser.parse_args()
    os.environ['ORION_CONTROL_HOME']='C:/orion/control';sys.path.insert(0,'C:/orion/releases/orion-control-plane-everreach-native-20261127')
    from shared.receipt import append_receipt,build_receipt,utc_now
    cid='cmd_'+uuid.uuid4().hex;started=utc_now();params={'job_id':args.job_id,'registry_sha256':args.registry_sha256,'bundle_sha256':args.bundle_sha256}
    append_receipt(build_receipt('orion-control','publish.memory_refresh','running',command_id=cid,actor='second-brain-operator',params=params,started_at=started))
    try:
        result=publish(SOURCE_ROOT,DEST_ROOT,CHECKER,args.job_id,args.registry_sha256,args.bundle_sha256)
        append_receipt(build_receipt('orion-control','publish.memory_refresh','success',command_id=cid,actor='second-brain-operator',params=params,started_at=started,completed_at=utc_now(),result=result))
        print(json.dumps(result),flush=True)
    except Exception as error:
        append_receipt(build_receipt('orion-control','publish.memory_refresh','failed',command_id=cid,actor='second-brain-operator',params=params,started_at=started,completed_at=utc_now(),error=type(error).__name__))
        raise


if __name__=='__main__':main()
