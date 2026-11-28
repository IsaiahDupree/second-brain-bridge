#!/usr/bin/env python3
"""Rebind registry ACL-checker paths to an inspected current Orion release.

The checker and handler hashes must already match every existing registry entry.
Source, builder and runtime pins are preserved; a backup and receipt are written.
"""
import argparse,hashlib,json,os,tempfile
from pathlib import Path


def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def rebind(registry:Path,checker:Path,handler:Path,expected:str,receipt:Path)->dict:
    if any(not p.is_absolute() or p.is_symlink() or p.resolve(strict=True)!=p or not p.is_file() for p in (registry,checker,handler)):
        raise ValueError('paths must be absolute, real files')
    if receipt.exists() or not receipt.parent.is_dir():raise ValueError('receipt must be new')
    raw=registry.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=expected:raise ValueError('registry changed')
    data=json.loads(raw);entries=data.get('vaults',{})
    if data.get('schema_version')!='1.0' or not entries:raise ValueError('unexpected registry')
    checker_hash,handler_hash=digest(checker),digest(handler)
    for entry in entries.values():
        if entry.get('acl_checker_sha256')!=checker_hash or entry.get('handler_sha256')!=handler_hash:raise ValueError('active release differs from registered security pins')
    for entry in entries.values():entry['acl_checker_path']=str(checker)
    encoded=(json.dumps(data,indent=2)+'\n').encode();backup=registry.with_name('knowledge-index-projects-'+expected+'.json')
    if backup.exists():
        if digest(backup)!=expected:raise ValueError('backup hash mismatch')
    else:
        with backup.open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
    fd,name=tempfile.mkstemp(prefix='.registry-',dir=registry.parent)
    try:
        with os.fdopen(fd,'wb') as f:f.write(encoded);f.flush();os.fsync(f.fileno())
        if digest(registry)!=expected:raise RuntimeError('registry changed before replace')
        os.replace(name,registry)
    finally:Path(name).unlink(missing_ok=True)
    result={'previous_sha256':expected,'registry_sha256':hashlib.sha256(encoded).hexdigest(),'checker_sha256':checker_hash,'handler_sha256':handler_hash,'rebound_entries':len(entries)}
    fd=os.open(receipt,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'w') as f:f.write(json.dumps(result)+'\n')
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for x in ('registry','checker','handler','receipt'):p.add_argument('--'+x,type=Path,required=True)
    p.add_argument('--expected',required=True);a=p.parse_args();print(json.dumps(rebind(a.registry,a.checker,a.handler,a.expected,a.receipt)))
