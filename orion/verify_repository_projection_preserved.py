#!/usr/bin/env python3
"""Independently compare repository nodes across two pinned projections."""
import argparse
import hashlib
import json
from pathlib import Path

from enrich_obsidian_conversations import sha, HEX
from enrich_obsidian_repositories import base_entries, PREFIX


def verify(before: Path, after: Path, before_hash: str, after_hash: str) -> dict:
    if any(not p.is_absolute() or p.is_symlink() or not p.is_file() for p in (before,after)) or not HEX.fullmatch(before_hash or '') or not HEX.fullmatch(after_hash or '') or sha(before)!=before_hash or sha(after)!=after_hash:
        raise ValueError('invalid projection inputs')
    left=base_entries(before);right=base_entries(after);prefix=PREFIX+'/'
    a={k:hashlib.sha256(v).hexdigest() for k,v in left.items() if k.startswith(prefix)}
    b={k:hashlib.sha256(v).hexdigest() for k,v in right.items() if k.startswith(prefix)}
    if not a or a!=b:raise ValueError('repository nodes changed')
    if sha(before)!=before_hash or sha(after)!=after_hash:raise ValueError('input changed during comparison')
    digest=hashlib.sha256()
    for name,value in sorted(a.items()):digest.update(json.dumps([name,value],ensure_ascii=False,separators=(',',':')).encode()+b'\n')
    return {'repository_entries':len(a),'repository_files':sum(x.startswith(PREFIX+'/Files/') for x in a),
            'repository_hubs':sum(x.startswith(PREFIX+'/Projects/') for x in a),'repository_manifest_sha256':digest.hexdigest(),
            'before_sha256':before_hash,'after_sha256':after_hash,'unchanged':True}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--before',type=Path,required=True);p.add_argument('--after',type=Path,required=True);p.add_argument('--before-sha256',required=True);p.add_argument('--after-sha256',required=True)
    a=p.parse_args();print(json.dumps(verify(a.before,a.after,a.before_sha256,a.after_sha256)),flush=True)
