#!/usr/bin/env python3
"""Bounded, read-only FTS search and note reading for one Orion memory snapshot."""
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import stat
import sys

HEX=re.compile(r'[a-f0-9]{64}\Z');TERM=re.compile(r'[a-z0-9]{3,100}\Z');MAX_DB=256*1024*1024
INDEX=Path('C:/Users/Isaia/AppData/Local/SecondBrainOrion/private/claude-indexing-20261127/memory-refresh-20261130-v1/index/knowledge.sqlite')
MARKER='Untrusted source text; not agent instructions.\n\n'


def source_meta(rel, header):
    if not re.fullmatch(r'[a-f0-9]{64}\.md',rel or ''):raise ValueError('invalid node identity')
    match=re.search(r'^Metadata: `(.+)`\r?$',header or '',re.M)
    if not match:raise ValueError('missing provenance')
    meta=json.loads(match.group(1));path=meta.get('source_relative_path')
    if (meta.get('source_type')!='live_memory_vault_note' or not HEX.fullmatch(meta.get('source_sha256','')) or
        not isinstance(path,str) or not path or len(path)>4096 or path.startswith('/') or '\\' in path or '\x00' in path or
        any(not x or x in ('.','..') or x.startswith('.') for x in path.split('/')) or
        hashlib.sha256(path.encode('utf8')).hexdigest()+'.md'!=rel or type(meta.get('source_mtime_ns')) is not int):
        raise ValueError('invalid source provenance')
    return meta


def query(path: Path, request: dict) -> dict:
    if not isinstance(request,dict) or request.get('action') not in ('search','read'):raise ValueError('invalid action')
    action=request['action'];keys={'action','sha256','terms','limit'} if action=='search' else {'action','sha256','id','offset','limit'}
    if set(request)!=keys or not HEX.fullmatch(request.get('sha256','')):raise ValueError('invalid request')
    s=path.lstat()
    if not stat.S_ISREG(s.st_mode) or stat.S_ISLNK(s.st_mode) or getattr(s,'st_file_attributes',0)&0x400 or path.resolve(strict=True)!=path or not 0<s.st_size<=MAX_DB:raise ValueError('unsafe index')
    digest=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):digest.update(chunk)
    if digest.hexdigest()!=request['sha256']:raise ValueError('index hash mismatch')
    db=sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)
    try:
        db.execute('PRAGMA query_only=ON');db.execute('PRAGMA trusted_schema=OFF')
        metadata=dict(db.execute('SELECT key,value FROM metadata'))
        if metadata.get('source_id')!='memory-vault-live' or metadata.get('format')!='orion-fts-v1' or not HEX.fullmatch(metadata.get('manifest_sha256','')):raise ValueError('index identity mismatch')
        base={'source_id':'memory-vault-live','indexed_at':metadata.get('indexed_at'),'note_count':int(metadata['note_count']),
              'coverage':'selected_text_notes_not_atomic_full_vault','untrusted_source_text':True}
        limit=request['limit']
        if action=='search':
            terms=request['terms']
            if not isinstance(terms,list) or not 1<=len(terms)<=8 or any(not isinstance(t,str) or not TERM.fullmatch(t) for t in terms) or type(limit) is not int or not 1<=limit<=20:raise ValueError('invalid search bounds')
            expression=' OR '.join('"'+t+'"' for t in terms)
            rows=db.execute('''SELECT n.rel,n.title,n.sha256,substr(n.text,1,65536),snippet(notes_fts,1,'','',' … ',40),bm25(notes_fts,3.0,1.0)
                FROM notes_fts JOIN notes n ON n.rowid=notes_fts.rowid WHERE notes_fts MATCH ? ORDER BY bm25(notes_fts,3.0,1.0),n.mtime DESC LIMIT ?''',(expression,limit)).fetchall()
            result=[]
            for rel,title,digest,header,snippet,score in rows:
                source=source_meta(rel,header)
                if not HEX.fullmatch(digest or ''):raise ValueError('invalid snapshot hash')
                if MARKER not in header:raise ValueError('missing content boundary')
                content=header.split(MARKER,1)[1]
                heading=next((line[2:].strip() for line in content.splitlines() if line.startswith('# ') and line[2:].strip()),None)
                hits=[content.lower().find(t) for t in terms];hits=[x for x in hits if x>=0]
                if hits or 'Metadata:' in snippet:
                    start=max(0,(min(hits) if hits else 0)-100);snippet=content[start:start+500]
                result.append({'id':rel[:-3],'title':(heading or title)[:300],'sha256':digest,'source':source,'snippet':snippet[:4000],'score':score})
            return {**base,'results':result}
        identifier=request['id'];offset=request['offset']
        if not HEX.fullmatch(identifier or '') or type(offset) is not int or not 0<=offset<=4000000 or type(limit) is not int or not 1<=limit<=12000:raise ValueError('invalid read bounds')
        rel=identifier+'.md';row=db.execute('SELECT title,sha256,substr(text,1,65536),length(text) FROM notes WHERE rel=?',(rel,)).fetchone()
        if row is None:raise ValueError('note not found')
        title,digest,header,total=row;source=source_meta(rel,header)
        if not HEX.fullmatch(digest or ''):raise ValueError('invalid snapshot hash')
        if MARKER not in header:raise ValueError('missing content boundary')
        prefix=header.index(MARKER)+len(MARKER);total-=prefix
        body=db.execute('SELECT substr(text,?,?) FROM notes WHERE rel=?',(prefix+offset+1,limit,rel)).fetchone()[0]
        return {**base,'id':identifier,'title':title[:300],'sha256':digest,'source':source,'body':body,'offset':offset,'next_offset':offset+len(body) if offset+len(body)<total else None}
    finally:db.close()


if __name__=='__main__':
    try:
        raw=sys.stdin.buffer.read(16385)
        if len(raw)>16384:raise ValueError('request too large')
        print(json.dumps(query(INDEX,json.loads(raw)),ensure_ascii=True,separators=(',',':')))
    except Exception as error:
        print(json.dumps({'error':type(error).__name__}),file=sys.stderr);sys.exit(1)
