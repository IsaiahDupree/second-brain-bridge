#!/usr/bin/env python3
"""Verify a staged memory manifest against an Orion-built SQLite snapshot."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sqlite3

from query_live_memory import source_meta

HEX=re.compile(r'[a-f0-9]{64}\Z')


def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()


def verify(index: Path, expected_index: str, manifest: Path, expected_manifest: str) -> dict:
    if not HEX.fullmatch(expected_index or '') or not HEX.fullmatch(expected_manifest or '') or index.is_symlink() or manifest.is_symlink() or not index.is_file() or not manifest.is_file() or sha(index)!=expected_index or sha(manifest)!=expected_manifest:
        raise ValueError('unsafe or changed input')
    if manifest.stat().st_size>64*1024*1024 or index.stat().st_size>256*1024*1024:raise ValueError('input exceeds limit')
    m=json.loads(manifest.read_text('utf8'));files=m.get('files')
    if m.get('format')!='live-memory-vault-stage-v1' or m.get('coverage')!='selected_text_notes_not_atomic_full_vault' or not isinstance(files,list) or not 1<=len(files)<=100000 or m.get('counts',{}).get('included_files')!=len(files):
        raise ValueError('invalid stage manifest')
    by_name={}
    for f in files:
        name=f.get('staged_file');path=f.get('source_relative_path')
        if not isinstance(path,str) or not isinstance(name,str) or not HEX.fullmatch(f.get('staged_sha256','')) or not HEX.fullmatch(f.get('source_sha256','')) or hashlib.sha256(path.encode()).hexdigest()+'.md'!=name or name in by_name:
            raise ValueError('invalid source manifest entry')
        by_name[name]=f
    db=sqlite3.connect(index.as_uri()+'?mode=ro',uri=True)
    try:
        db.execute('PRAGMA query_only=ON');db.execute('PRAGMA trusted_schema=OFF')
        if db.execute('PRAGMA quick_check').fetchone()!=('ok',):raise ValueError('index integrity failed')
        meta=dict(db.execute('SELECT key,value FROM metadata'))
        if meta.get('format')!='orion-fts-v1' or meta.get('source_id')!='memory-vault-live' or int(meta.get('note_count','-1'))!=len(files) or int(meta.get('lossy_notes','-1'))!=0:
            raise ValueError('index metadata mismatch')
        seen=set()
        for name,digest,header in db.execute('SELECT rel,sha256,substr(text,1,65536) FROM notes ORDER BY rel'):
            if name not in by_name or name in seen or digest!=by_name[name]['staged_sha256']:raise ValueError('index manifest mismatch')
            source=source_meta(name,header);expected=by_name[name]
            if any(source[k]!=expected[k] for k in ('source_type','source_relative_path','source_sha256','source_mtime_ns')):raise ValueError('source provenance mismatch')
            seen.add(name)
        if len(seen)!=len(files):raise ValueError('incomplete index')
    finally:db.close()
    if sha(index)!=expected_index or sha(manifest)!=expected_manifest:raise ValueError('input changed during verification')
    return {'source_id':'memory-vault-live','note_count':len(files),'index_sha256':expected_index,'stage_manifest_sha256':expected_manifest,
            'indexed_at':meta['indexed_at'],'coverage':m['coverage'],'counts':m['counts']}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--index',type=Path,required=True);p.add_argument('--index-sha256',required=True);p.add_argument('--manifest',type=Path,required=True);p.add_argument('--manifest-sha256',required=True)
    a=p.parse_args();print(json.dumps(verify(a.index,a.index_sha256,a.manifest,a.manifest_sha256)),flush=True)
