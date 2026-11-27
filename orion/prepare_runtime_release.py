#!/usr/bin/env python3
"""Prepare a pinned additive Orion runtime; never switch or restart a service.

Run on Orion Windows. The retained release, private extension bundle and
launcher are inputs. A newly created output release retains all old features.
"""
from __future__ import annotations
import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import uuid

FILES = {'orion_workers.py': 'workers/orion_workers.py',
         'orion-worker-job.schema.json': 'shared/orion-worker-job.schema.json',
         'knowledge_worker.py': 'workers/knowledge_worker.py',
         'private_job_routing.py': 'workers/private_job_routing.py',
         'build_index.py': 'workers/build_index.py',
         'check_private_acl.ps1': 'workers/check_private_acl.ps1'}

def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''): h.update(chunk)
    return h.hexdigest()

def prepare(old: Path, stage: Path, launcher: Path, launcher_sha: str, output: Path, private_root: Path, registry: Path) -> dict:
    if sys.platform != 'win32': raise RuntimeError('run only on Orion Windows')
    for path in (old, stage, launcher, private_root, registry.parent):
        if not path.is_absolute() or path.resolve(strict=True) != path: raise ValueError('all inputs must be absolute real paths')
    if not old.is_dir() or not stage.is_dir() or not private_root.is_dir(): raise ValueError('required directory unavailable')
    if not output.is_absolute() or output.exists() or output.parent.resolve(strict=True) != output.parent:
        raise ValueError('output must be a new absolute path in a real directory')
    if output == old or old in output.parents or output in old.parents: raise ValueError('releases must be separate')
    manifest = json.loads((stage/'manifest.json').read_text(encoding='utf-8'))
    if set(manifest.get('files', {})) != set(FILES): raise ValueError('unexpected extension manifest')
    if any(digest(stage/name) != expected for name, expected in manifest['files'].items()): raise ValueError('extension file hash mismatch')
    if digest(old/'workers/orion_workers.py') != manifest['input_worker_sha256'] or digest(old/'shared/orion-worker-job.schema.json') != manifest['input_schema_sha256']:
        raise ValueError('retained runtime changed')
    if digest(launcher) != launcher_sha: raise ValueError('retained launcher changed')
    original = launcher.read_text(encoding='utf-8-sig')
    anchor = '$ErrorActionPreference = "Stop"'
    if original.count(anchor) != 1: raise ValueError('launcher anchor missing or ambiguous')
    if any("'" in str(v) for v in (private_root, registry)): raise ValueError('unsupported path quoting')
    setup = "\n".join([anchor, f"$env:ORION_KNOWLEDGE_JOBS_ROOT = '{private_root}'",
                       f"$env:ORION_KNOWLEDGE_INDEX_REGISTRY = '{registry}'",
                       f"$env:ORION_KNOWLEDGE_ACL_CHECKER_SHA256 = '{manifest['files']['check_private_acl.ps1']}'"])
    ast.parse((stage/'orion_workers.py').read_text(encoding='utf8'))
    schema = json.loads((stage/'orion-worker-job.schema.json').read_text(encoding='utf8'))
    if schema['properties']['job_type']['enum'].count('knowledge.vault_index') != 1: raise ValueError('schema does not contain exactly one index job')
    sys.path.insert(0, str(old))
    from shared.receipt import append_receipt, build_receipt, utc_now
    command_id='cmd_'+uuid.uuid4().hex; started=utc_now()
    plan={'old_runtime':str(old),'new_runtime':str(output),'old_launcher':str(launcher),'launcher_sha256':launcher_sha,'private_root':str(private_root),'registry':str(registry),'switched':False}
    append_receipt(build_receipt('orion-control','prepare.knowledge_index','running',command_id=command_id,actor='second-brain-operator',params=plan,started_at=started))
    try:
        shutil.copytree(old, output, ignore=shutil.ignore_patterns('__pycache__','.git'), symlinks=True)
        for source, target in FILES.items():
            destination=output/target; destination.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(stage/source,destination)
            if digest(destination) != manifest['files'][source]: raise RuntimeError('copied extension hash mismatch')
        (output/'knowledge-index-launcher.ps1').write_text(original.replace(anchor,setup,1),encoding='utf-8')
        result={**plan,'command_id':command_id,'extension_files':manifest['files'],'new_launcher_sha256':digest(output/'knowledge-index-launcher.ps1')}
        (output/'KNOWLEDGE-INDEX-PREPARED.json').write_text(json.dumps(result,indent=2),encoding='utf8')
        append_receipt(build_receipt('orion-control','prepare.knowledge_index','success',command_id=command_id,actor='second-brain-operator',params=plan,started_at=started,completed_at=utc_now(),result=result))
        return result
    except Exception as error:
        append_receipt(build_receipt('orion-control','prepare.knowledge_index','failed',command_id=command_id,actor='second-brain-operator',params=plan,started_at=started,completed_at=utc_now(),error=type(error).__name__))
        raise

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('old','stage','launcher','output','private-root','registry'): p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--launcher-sha256',required=True)
    a=p.parse_args(); print(json.dumps(prepare(a.old,a.stage,a.launcher,a.launcher_sha256,a.output,a.private_root,a.registry)))
