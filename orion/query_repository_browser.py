#!/usr/bin/env python3
"""Read a bounded page from a pinned repository folder-membership index."""
import json
from pathlib import Path
import re
import sqlite3
import sys

from enrich_obsidian_repositories import checked_file

FOLDER = re.compile(r'[a-f0-9]{16}\Z')
HEX = re.compile(r'[a-f0-9]{64}\Z')
MAX_INDEX = 256 * 1024 * 1024
INDEX_NAME = re.compile(r'repository-browser-[a-z0-9-]{1,64}\.sqlite\Z')
INDEX_ROOT = Path('C:/Users/Isaia/AppData/Local/SecondBrainOrion/private/claude-indexing-20261127')


def index_path(name: str) -> Path:
    """Choose only a named snapshot within the private browser directory."""
    if not isinstance(name, str) or not INDEX_NAME.fullmatch(name):
        raise ValueError('invalid browser snapshot name')
    return INDEX_ROOT / name


def is_environment(source_path: str) -> bool:
    parts=source_path.lower().split('/')[1:-1]
    return any(x in ('venv','.venv','env','.env','site-packages','node_modules') or x.startswith(('venv_','.venv_')) for x in parts)


def query(path: Path, expected_sha256: str, folder: str, offset: int, limit: int, scope: str = 'all') -> dict:
    if not isinstance(folder,str) or not FOLDER.fullmatch(folder) or type(offset) is not int or not 0 <= offset <= 1000000 or type(limit) is not int or not 1 <= limit <= 100 or scope not in ('all','other','environment'):
        raise ValueError('invalid folder or pagination')
    checked_file(path,expected_sha256,MAX_INDEX)
    db=sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)
    try:
        db.execute('PRAGMA query_only=ON'); db.execute('PRAGMA trusted_schema=OFF'); db.create_function('is_environment',1,is_environment,deterministic=True)
        meta=dict(db.execute('SELECT key,value FROM metadata'))
        if meta.get('format')!='repository-browser-v1' or not HEX.fullmatch(meta.get('projection_sha256','')):
            raise ValueError('invalid browser index')
        row=db.execute('SELECT name FROM folders WHERE id=?',(folder,)).fetchone()
        if row is None: raise ValueError('folder not found')
        all_count,environment_count=db.execute('SELECT count(*),coalesce(sum(is_environment(source_path)),0) FROM files WHERE folder_id=?',(folder,)).fetchone()
        condition='' if scope=='all' else ' AND is_environment(source_path)='+('1' if scope=='environment' else '0')
        total=all_count if scope=='all' else environment_count if scope=='environment' else all_count-environment_count
        rows=db.execute('SELECT source_path,id,batch,coverage FROM files WHERE folder_id=?'+condition+' ORDER BY source_path LIMIT ? OFFSET ?', (folder,limit,offset)).fetchall()
        results=[]
        for rel,identifier,batch,coverage in rows:
            if not HEX.fullmatch(identifier) or type(batch) is not int or not 0<=batch<=100000 or coverage not in ('filtered_orion_coding_batch_snapshot','recovered_partial_interrupted_repository_stage'):
                raise ValueError('invalid file record')
            results.append({'path':rel,'id':identifier,'batch':batch,'coverage':coverage,'environment_path':is_environment(rel)})
        return {'folder_id':folder,'name':row[0],'total':total,'all_count':all_count,'environment_count':environment_count,'scope':scope,'offset':offset,'next_offset':offset+len(results) if offset+len(results)<total else None,'files':results,'projection_sha256':meta['projection_sha256'],'coverage':'dated_filtered_folder_membership_may_be_partial','untrusted_source_text':True}
    finally: db.close()


if __name__ == '__main__':
    raw=sys.stdin.buffer.read(4097)
    if len(raw)>4096: raise ValueError('request too large')
    request=json.loads(raw)
    if set(request)!={'sha256','folder','offset','limit','scope','index'}: raise ValueError('invalid request')
    path=index_path(request['index'])
    print(json.dumps(query(path,request['sha256'],request['folder'],request['offset'],request['limit'],request['scope']),ensure_ascii=True,separators=(',',':')))
