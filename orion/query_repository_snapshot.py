#!/usr/bin/env python3
"""Bounded read-only access to one pinned Orion repository snapshot."""
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import sqlite3
import stat
import sys

HEX=re.compile(r'[a-f0-9]{64}\Z');TERM=re.compile(r'[a-z0-9]{3,100}\Z');MAX_DB=256*1024*1024


def is_environment(source_path):
    # Keep in sync with the folder browser; this is a path heuristic, not proof of authorship.
    parts=source_path.lower().split('/')[1:-1]
    return any(x in ('venv','.venv','env','.env','site-packages','node_modules') or x.startswith(('venv_','.venv_')) for x in parts)


def query(path:Path,request:dict,source_id='orion-repos-0'):
    if not isinstance(request,dict) or request.get('action') not in ('search','read'):raise ValueError('invalid action')
    action=request['action'];expected={'action','sha256','terms','limit'} if action=='search' else {'action','sha256','id','offset','limit'}
    if (set(request)!=expected and not (action=='search' and set(request)==expected|{'scope'})) or not isinstance(request.get('sha256'),str) or not HEX.fullmatch(request['sha256']):raise ValueError('invalid request')
    st=path.lstat()
    if not stat.S_ISREG(st.st_mode) or stat.S_ISLNK(st.st_mode) or getattr(st,'st_file_attributes',0)&0x400 or path.resolve(strict=True)!=path or not 0<st.st_size<=MAX_DB:raise ValueError('unsafe index')
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    if h.hexdigest()!=request['sha256']:raise ValueError('snapshot hash mismatch')
    db=sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)
    try:
        db.execute('PRAGMA query_only=ON');db.execute('PRAGMA trusted_schema=OFF');db.create_function('is_environment',1,is_environment,deterministic=True)
        meta=dict(db.execute('SELECT key,value FROM metadata'))
        if not re.fullmatch(r'orion-repos-(?:0|[1-9][0-9]{0,5})',source_id) or meta.get('source_id')!=source_id or meta.get('format')!='orion-fts-v1' or not HEX.fullmatch(meta.get('manifest_sha256','')):raise ValueError('index identity mismatch')
        coverage=meta.get('coverage','filtered_orion_coding_batch_snapshot')
        if coverage not in ('filtered_orion_coding_batch_snapshot','recovered_partial_interrupted_repository_stage'):raise ValueError('invalid index coverage')
        base={'source_id':source_id,'indexed_at':meta.get('indexed_at'),'note_count':int(meta['note_count']),'coverage':coverage,'untrusted_source_text':True}
        limit=request['limit']
        if action=='search':
            terms=request['terms']
            scope=request.get('scope','other')
            if not isinstance(terms,list) or not 1<=len(terms)<=8 or any(not isinstance(t,str) or not TERM.fullmatch(t) for t in terms) or type(limit) is not int or not 1<=limit<=20 or scope not in ('all','other','environment'):raise ValueError('invalid search bounds')
            expr=' OR '.join('"'+t+'"' for t in terms)
            condition='' if scope=='all' else ' AND is_environment(n.title)='+('1' if scope=='environment' else '0')
            rows=db.execute('''SELECT n.rel,n.title,n.sha256,snippet(notes_fts,1,'','',' … ',40),bm25(notes_fts,3.0,1.0)
                FROM notes_fts JOIN notes n ON n.rowid=notes_fts.rowid WHERE notes_fts MATCH ?'''+condition+'''
                ORDER BY bm25(notes_fts,3.0,1.0),n.mtime DESC LIMIT ?''',(expr,limit)).fetchall()
            results=[]
            for rel,title,digest,snippet,score in rows:
                node=PurePosixPath(rel)
                if len(node.parts)!=1 or node.suffix!='.md' or not HEX.fullmatch(node.stem) or not HEX.fullmatch(digest):raise ValueError('invalid indexed node')
                results.append({'id':node.stem,'title':title[:300],'sha256':digest,'snippet':snippet[:4000],'score':score,'environment_path':is_environment(title)})
            return {**base,'results':results,'search_scope':scope,'filter_method':'path_heuristic_not_authorship'}
        identifier=request['id'];offset=request['offset']
        if not isinstance(identifier,str) or not HEX.fullmatch(identifier) or type(offset) is not int or not 0<=offset<=1000000 or type(limit) is not int or not 1<=limit<=12000:raise ValueError('invalid read bounds')
        row=db.execute('SELECT title,sha256,substr(text,?,?),length(text) FROM notes WHERE rel=?',(offset+1,limit,identifier+'.md')).fetchone()
        if row is None:raise ValueError('note not found')
        title,digest,text,total=row
        if not HEX.fullmatch(digest):raise ValueError('invalid note hash')
        return {**base,'id':identifier,'title':title[:300],'sha256':digest,'body':text,'next_offset':offset+len(text) if offset+len(text)<total else None}
    finally:db.close()


def main():
    raw=sys.stdin.buffer.read(16385)
    if len(raw)>16384:raise ValueError('request too large')
    path=Path('C:/Users/Isaia/AppData/Local/SecondBrainOrion/private/claude-indexing-20261127/repository-index-batch0/knowledge.sqlite')
    print(json.dumps(query(path,json.loads(raw)),ensure_ascii=True,separators=(',',':')))


if __name__=='__main__':
    try:main()
    except Exception as error:
        print(json.dumps({'error':type(error).__name__}),file=sys.stderr);sys.exit(1)
