#!/usr/bin/env python3
"""Add folder-browser links to an unchanged, previously verified overview copy."""
import argparse
import hashlib
import os
from pathlib import Path
import re
import tarfile
import tempfile

PREFIX='Second Brain Projection/Repository Snapshots/Projects/'
OLD=b'[Open Second Brain Workbench](http://127.0.0.1:8842/)'


def update(archive:Path,vault:Path,expected:str,expected_hubs:int=69)->int:
    if not re.fullmatch(r'[a-f0-9]{64}',expected or '') or not isinstance(expected_hubs,int) or not 1<=expected_hubs<=10000 or archive.is_symlink() or not archive.is_file() or vault.is_symlink() or not vault.is_dir():
        raise ValueError('invalid archive or vault')
    if hashlib.sha256(archive.read_bytes()).hexdigest()!=expected:raise ValueError('archive hash mismatch')
    changes=[]
    with tarfile.open(archive,'r:gz') as tf:
        for member in tf:
            if not member.name.startswith(PREFIX):continue
            match=re.fullmatch(re.escape(PREFIX)+r'[^/]+ ([a-f0-9]{16})\.md',member.name)
            if not match or not member.isfile() or member.size>1024*1024:raise ValueError('invalid hub entry')
            content=tf.extractfile(member).read()
            if content.count(OLD)!=1:raise ValueError('unexpected hub content')
            target=vault.joinpath(*member.name.split('/'))
            if target.is_symlink() or not target.is_file() or target.read_bytes()!=content:raise ValueError('hub changed since projection')
            new=content.replace(OLD,f'[Browse indexed files](http://127.0.0.1:8842/?repository={match.group(1)})'.encode())
            changes.append((target,content,new))
    if len(changes)!=expected_hubs or len({str(p) for p,_,_ in changes})!=expected_hubs:raise ValueError('unexpected hub inventory')
    for target,old,new in changes:
        if target.is_symlink() or target.read_bytes()!=old:raise ValueError('hub changed during update')
        fd,tmp=tempfile.mkstemp(prefix='.hub-link-',dir=target.parent)
        try:
            with os.fdopen(fd,'wb') as stream:stream.write(new);stream.flush();os.fsync(stream.fileno())
            if target.is_symlink() or target.read_bytes()!=old:raise ValueError('hub changed before replacement')
            os.replace(tmp,target)
        finally:Path(tmp).unlink(missing_ok=True)
    return len(changes)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--archive',type=Path,required=True);p.add_argument('--vault',type=Path,required=True);p.add_argument('--sha256',required=True);p.add_argument('--expected-hubs',type=int,default=69)
    a=p.parse_args();print(f'updated {update(a.archive,a.vault,a.sha256,a.expected_hubs)} repository hubs')
