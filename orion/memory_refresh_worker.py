"""Registry-pinned typed Orion worker for a private memory refresh.

The only network input is a pre-registered loopback transfer server. Callers
cannot choose executable paths, hosts or output paths. A scoped private token
and the job root must be provisioned before submission.
"""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import platform
import re

from workers import knowledge_worker as common

KIND='knowledge.memory_refresh'
PARAMETERS=['source_id','registry_sha256','bundle_sha256','timeout_sec']
ID=re.compile(r'[a-z0-9][a-z0-9-]{0,63}\Z')
HEX=re.compile(r'[a-f0-9]{64}\Z')
FIELDS={'bundle_path','bundle_sha256','python_path','python_sha256','token_path','port','handler_sha256','acl_checker_path','acl_checker_sha256'}


def registry_path():
    value=os.environ.get('ORION_MEMORY_REFRESH_REGISTRY')
    if not value:raise ValueError('memory refresh registry is not configured')
    return common.safe_path(value)


def registered(source_id,registry_sha,bundle_sha):
    if not isinstance(source_id,str) or not ID.fullmatch(source_id) or not HEX.fullmatch(registry_sha or '') or not HEX.fullmatch(bundle_sha or ''):raise ValueError('source and SHA-256 pins are required')
    registry=registry_path()
    if registry.stat().st_size>1024*1024:raise ValueError('registry exceeds size limit')
    raw=registry.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=registry_sha:raise ValueError('registry hash mismatch')
    document=json.loads(raw);entry=document.get('sources',{}).get(source_id) if document.get('schema_version')=='1.0' else None
    if not isinstance(entry,dict) or set(entry)!=FIELDS:raise ValueError('source is not registered with complete pins')
    bundle=common.safe_path(entry['bundle_path']);python=common.safe_path(entry['python_path']);token=common.safe_path(entry['token_path']);checker=common.safe_path(entry['acl_checker_path'])
    if type(entry['port']) is not int or not 1024<=entry['port']<=65535:raise ValueError('invalid registered loopback port')
    if entry['bundle_sha256']!=bundle_sha or common.sha(bundle)!=bundle_sha:raise ValueError('bundle hash mismatch')
    if not HEX.fullmatch(entry['python_sha256'] or '') or common.sha(python)!=entry['python_sha256']:raise ValueError('Python hash mismatch')
    if not HEX.fullmatch(entry['handler_sha256'] or '') or common.sha(Path(__file__).resolve())!=entry['handler_sha256']:raise ValueError('handler hash mismatch')
    if not HEX.fullmatch(entry['acl_checker_sha256'] or '') or common.sha(checker)!=entry['acl_checker_sha256']:raise ValueError('ACL checker hash mismatch')
    if checker!=Path(common.__file__).with_name('check_private_acl.ps1').resolve() or entry['acl_checker_sha256']!=os.environ.get('ORION_KNOWLEDGE_ACL_CHECKER_SHA256'):raise ValueError('private ACL checker pin mismatch')
    if token.stat().st_size!=64 or not HEX.fullmatch(token.read_text('ascii')):raise ValueError('invalid token file')
    return entry


def validate(params,input_root):
    if not isinstance(params,dict) or set(params)-set(PARAMETERS):raise ValueError('only registered source, pins and deadline are accepted')
    timeout=params.get('timeout_sec',1800)
    if type(timeout) is not int or not 60<=timeout<=3600:raise ValueError('invalid deadline')
    registered(params.get('source_id'),params.get('registry_sha256'),params.get('bundle_sha256'))
    return {key:params[key] for key in PARAMETERS if key!='timeout_sec'}|{'timeout_sec':timeout},'cpu-heavy',0


def command(job,job_dir,input_root,environment):
    params=job['params'];actual,_,_=validate(params,input_root)
    if actual!=params or platform.system()!='Windows':raise ValueError('job parameters changed or host is not Orion Windows')
    entry=registered(params['source_id'],params['registry_sha256'],params['bundle_sha256'])
    output=common.safe_path(str(job_dir/'out'),directory=True)
    if any(output.iterdir()):raise ValueError('job output must be empty')
    checker=Path(entry['acl_checker_path'])
    for path,harden in [(registry_path(),False),(Path(entry['bundle_path']),False),(Path(entry['token_path']),False),
                        (common.safe_path(str(job_dir.parent),directory=True),False),(common.safe_path(str(job_dir),directory=True),False),(output,True)]:
        common.inspect_acl(checker,path,harden_empty=harden)
    if any(output.iterdir()):raise ValueError('job output changed during ACL verification')
    job['runtime']={'source_id':params['source_id'],'registry_sha256':params['registry_sha256'],'bundle_sha256':params['bundle_sha256'],
                    'coverage':'selected_text_notes_not_atomic_full_vault'}
    return [entry['python_path'],entry['bundle_path'],'--port',str(entry['port']),'--token',entry['token_path'],
            '--output',str(output),'--timeout',str(params['timeout_sec'])],job_dir,environment
