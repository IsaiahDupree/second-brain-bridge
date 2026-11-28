#!/usr/bin/env python3
"""Extract only regular Markdown/text notes into a new private Orion staging tree.

Archive is a task-owned transfer from the selected vault; never extracts links,
hidden paths, absolute paths, or non-note attachments. Operator must establish
Windows private ACLs on the archive and parent before invoking this script.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import stat
import tarfile

MAX_FILE=4*1024*1024
MAX_FILES=100_000
MAX_TOTAL=1024*1024*1024
EXTENSIONS={'.md','.markdown','.txt'}

def extract(archive: Path, output: Path, expected_sha256: str) -> dict:
    if not archive.is_absolute() or not output.is_absolute(): raise ValueError('absolute paths required')
    info=archive.lstat()
    if not stat.S_ISREG(info.st_mode) or archive.is_symlink() or getattr(info,'st_file_attributes',0)&0x400: raise ValueError('archive must be a regular file')
    if output.exists() or not output.parent.is_dir() or output.parent.is_symlink(): raise ValueError('output must be a new directory beneath a private parent')
    h=hashlib.sha256()
    with archive.open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    if h.hexdigest()!=expected_sha256:raise ValueError('archive hash mismatch')
    output.mkdir(mode=0o700)
    count=0;total=0;ignored=0;seen=set();manifest=hashlib.sha256()
    with tarfile.open(archive,'r:*') as tf:
        for item in tf:
            name=item.name
            if '\\' in name or name.startswith('/') or ':' in name: raise ValueError('invalid archive path')
            parts=PurePosixPath(name).parts
            if not parts or any(part in ('..','') for part in parts):raise ValueError('unsafe archive path')
            parts=tuple(part for part in parts if part!='.')
            if not parts:continue
            if any(part.startswith('.') for part in parts):ignored+=1;continue
            if not item.isfile() or Path(parts[-1]).suffix.lower() not in EXTENSIONS:
                ignored+=1;continue
            if item.size>MAX_FILE or item.size<0:raise ValueError('note exceeds limit')
            total+=item.size
            if total>MAX_TOTAL or count>=MAX_FILES:raise ValueError('staged vault exceeds limit')
            rel='/'.join(parts);key=rel.casefold()
            if key in seen:raise ValueError('duplicate or case-colliding note path')
            seen.add(key);dest=output.joinpath(*parts);dest.parent.mkdir(parents=True,exist_ok=True)
            stream=tf.extractfile(item)
            if stream is None:raise ValueError('missing file data')
            content=stream.read(MAX_FILE+1)
            if len(content)!=item.size:raise ValueError('file data length mismatch')
            with dest.open('xb') as f:f.write(content)
            os.utime(dest,(item.mtime,item.mtime))
            digest=hashlib.sha256(content).hexdigest()
            manifest.update(json.dumps([rel,digest],ensure_ascii=False,separators=(',',':')).encode()+b'\n')
            count+=1
    after=archive.stat()
    if (info.st_size,info.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):raise RuntimeError('archive changed while staging')
    if count==0:raise ValueError('archive contains no indexable notes')
    return {'notes':count,'bytes':total,'ignored_entries':ignored,'archive_sha256':h.hexdigest(),'staging_manifest_sha256':manifest.hexdigest(),'coverage':'transferred_markdown_and_text_only','output':str(output)}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--archive',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--sha256',required=True)
    a=p.parse_args();print(json.dumps(extract(a.archive,a.output,a.sha256)))
