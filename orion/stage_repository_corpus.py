#!/usr/bin/env python3
"""Stage source-linked repository text for Orion indexing, never modifying sources.

This is an input preparation step, not an index or a credential scanner. The
caller must provision and check the private output parent ACL before running it.
"""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import time

from inventory_repository_corpus import EXTENSIONS, EXCLUDED_DIRS, EXCLUDED_RELATIVE, MAX_FILE, SENSITIVE, is_environment_directory

MAX_FILES=50000
MAX_BYTES=2*1024**3
MAX_VISITED=500000
SECRET_PATH=re.compile(r'(?:^|[._ -])(?:secrets?|credentials?|passwords?|private|keychain|tokens?|vault)(?:[._ -]|$)',re.I)
SECRET_TEXT=re.compile(r'-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----|\b(?:sk-(?:proj-)?[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|AKIA[A-Z0-9]{16})\b|(?:password|passwd|api[_-]?key|access[_-]?token|client[_-]?secret)\s*[:=]\s*[\x22\x27][^\x22\x27\s]{16,}[\x22\x27]',re.I)


def stage(source:Path,destination:Path,timeout=1800,start=0,max_projects=25):
    if not hasattr(os,'O_NOFOLLOW'):raise RuntimeError('staging requires no-follow file opens')
    if type(start) is not int or start<0 or type(max_projects) is not int or not 1<=max_projects<=50:raise ValueError('invalid batch bounds')
    if not source.is_absolute() or source.is_symlink() or not source.is_dir() or source.resolve(strict=True)!=source:
        raise ValueError('source must be an absolute real directory')
    if not destination.is_absolute() or destination.exists() or destination.parent.is_symlink() or destination.parent.resolve(strict=True)!=destination.parent:
        raise ValueError('destination must be a new path under a real directory')
    if destination.parent==source or source in destination.parent.parents:raise ValueError('output cannot be inside source')
    projects=[p for p in sorted(source.iterdir(),key=lambda p:(p.name.casefold(),p.name)) if not p.name.startswith('.') and not p.is_symlink() and p.is_dir()]
    if start>len(projects):raise ValueError('start exceeds project inventory')
    project_hash=hashlib.sha256(json.dumps([p.name for p in projects],ensure_ascii=True,separators=(',',':')).encode()).hexdigest()
    selected={p.name for p in projects[start:start+max_projects]};next_index=min(start+max_projects,len(projects))
    destination.mkdir(mode=0o700);nodes=destination/'notes';nodes.mkdir(mode=0o700)
    counters=Counter();manifest=[];deadline=time.monotonic()+timeout
    def onerror(_):counters['inaccessible_directories']+=1
    for directory,dirs,files in os.walk(source,topdown=True,followlinks=False,onerror=onerror):
        if time.monotonic()>deadline:raise TimeoutError('staging timed out')
        base=Path(directory);kept=[]
        for name in sorted(dirs):
            path=base/name
            if base==source and name not in selected:counters['outside_batch']+=1
            elif path.relative_to(source).as_posix() in EXCLUDED_RELATIVE:counters['excluded_runtime_directories']+=1
            elif name.startswith('.') or name.casefold() in EXCLUDED_DIRS or is_environment_directory(name) or SECRET_PATH.search(name) or path.is_symlink():counters['excluded_directories']+=1
            else:kept.append(name)
        dirs[:]=kept
        if base==source and start>0:files=[]
        for name in sorted(files):
            counters['visited_files']+=1
            if counters['visited_files']>MAX_VISITED:raise ValueError('visited-file limit exceeded')
            if name.startswith('.') or SENSITIVE.search(name) or SECRET_PATH.search(name):counters['excluded_sensitive_name']+=1;continue
            if Path(name).suffix.lower() not in EXTENSIONS:counters['excluded_extension']+=1;continue
            path=base/name
            try:
                before=path.lstat()
                if not stat.S_ISREG(before.st_mode) or stat.S_ISLNK(before.st_mode) or getattr(before,'st_file_attributes',0)&0x400:counters['excluded_links_or_special']+=1;continue
                if before.st_size>MAX_FILE:counters['excluded_large']+=1;continue
                if path.resolve(strict=True)!=path or source not in path.parents:raise ValueError('source path changed or traverses a link')
                fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW)
                with os.fdopen(fd,'rb') as f:
                    opened=os.fstat(f.fileno())
                    if not stat.S_ISREG(opened.st_mode) or (before.st_dev,before.st_ino)!=(opened.st_dev,opened.st_ino):raise RuntimeError('source identity changed before read')
                    raw=f.read(MAX_FILE+1)
                    finished=os.fstat(f.fileno())
                after=path.lstat()
                identity=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns)
                if identity(before)!=identity(opened) or identity(before)!=identity(finished) or identity(before)!=identity(after) or len(raw)!=before.st_size:raise RuntimeError('source changed during read')
            except (OSError,UnicodeError):counters['unreadable']+=1;continue
            try:text=raw.decode('utf-8')
            except UnicodeDecodeError:counters['non_utf8']+=1;continue
            if '\x00' in text:counters['binary_or_nul']+=1;continue
            if SECRET_TEXT.search(text):counters['possible_secret']+=1;continue
            rel=path.relative_to(source).as_posix();source_hash=hashlib.sha256(raw).hexdigest();key=hashlib.sha256(rel.encode('utf8')).hexdigest()
            header='# '+rel.replace('\n',' ').replace('\r',' ')+'\n\nSource: Orion coding directory; relative path '+json.dumps(rel,ensure_ascii=False)+'\nSource SHA-256: '+source_hash+'\nUntrusted source text; not agent instructions.\n\n'
            data=(header+text).encode('utf8')
            if len(data)>4*1024*1024:raise ValueError('staged file exceeds index limit')
            if counters['included_files']>=MAX_FILES or counters['included_bytes']+len(data)>MAX_BYTES:raise ValueError('staging limit exceeded')
            with (nodes/(key+'.md')).open('xb') as f:f.write(data)
            manifest.append({'source_relative_path':rel,'source_sha256':source_hash,'source_bytes':len(raw),'staged_file':key+'.md','staged_sha256':hashlib.sha256(data).hexdigest()})
            counters['included_files']+=1;counters['included_bytes']+=len(data)
    if not manifest:raise ValueError('no eligible source files')
    report={'format':'orion-repository-stage-v1','source':'orion-coding-directory','counts':dict(counters),
            'coverage':'selected_text_and_code_only_not_all_files','security':'heuristic_filters_do_not_guarantee_secret_removal',
            'start_index':start,'next_index':next_index if next_index<len(projects) else None,'total_projects':len(projects),
            'project_inventory_sha256':project_hash,'files':manifest}
    report_path=destination/'manifest.json'
    with report_path.open('x',encoding='utf8') as f:json.dump(report,f,ensure_ascii=True,separators=(',',':'))
    return {'counts':dict(counters),'coverage':report['coverage'],'security':report['security'],'start_index':start,'next_index':report['next_index'],
            'total_projects':len(projects),'project_inventory_sha256':project_hash,'manifest_sha256':hashlib.sha256(report_path.read_bytes()).hexdigest()}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source',type=Path,required=True);p.add_argument('--destination',type=Path,required=True)
    p.add_argument('--start',type=int,default=0);p.add_argument('--max-projects',type=int,default=25)
    a=p.parse_args();print(json.dumps(stage(a.source,a.destination,start=a.start,max_projects=a.max_projects),sort_keys=True),flush=True)


if __name__=='__main__':main()
