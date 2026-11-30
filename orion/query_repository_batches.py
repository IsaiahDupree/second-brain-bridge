#!/usr/bin/env python3
"""Query registered Orion repository shards with per-shard verification."""
import json
from pathlib import Path
import sqlite3
import sys

from query_repository_snapshot import HEX, TERM, query

MAX_BATCHES=50


def run(root:Path,request:dict):
    if not isinstance(request,dict) or request.get('action') not in ('search','read'):raise ValueError('invalid action')
    action=request['action'];expected={'action','batches','terms','limit'} if action=='search' else {'action','batches','id','offset','limit'}
    if set(request)!=expected and not (action=='search' and set(request)==expected|{'scope'}):raise ValueError('invalid request fields')
    limit=request['limit']
    if action=='search':
        terms=request['terms']
        if type(limit) is not int or not 1<=limit<=20 or not isinstance(terms,list) or not 1<=len(terms)<=8 or any(not isinstance(t,str) or not TERM.fullmatch(t) for t in terms) or request.get('scope','other') not in ('all','other','environment'):raise ValueError('invalid search bounds')
    elif type(limit) is not int or not 1<=limit<=12000 or type(request['offset']) is not int or not 0<=request['offset']<=1000000 or not isinstance(request['id'],str) or not HEX.fullmatch(request['id']):raise ValueError('invalid read bounds')
    batches=request['batches']
    if not isinstance(batches,list) or not 1<=len(batches)<=MAX_BATCHES or (action=='read' and len(batches)!=1):raise ValueError('invalid batches')
    seen=set()
    for b in batches:
        if not isinstance(b,dict) or set(b)!={'batch','sha256','note_count'} or type(b['batch']) is not int or not 0<=b['batch']<=100000 or b['batch'] in seen or not isinstance(b['sha256'],str) or not HEX.fullmatch(b['sha256']) or type(b['note_count']) is not int or not 1<=b['note_count']<=50000:raise ValueError('invalid batch identity')
        seen.add(b['batch'])
    if not root.is_absolute() or root.is_symlink() or root.resolve(strict=True)!=root or not root.is_dir():raise ValueError('unsafe repository root')
    results=[];statuses=[]
    for b in batches:
        number=b['batch'];directory=root/f'repository-index-batch{number}'
        try:
            if directory.is_symlink() or directory.resolve(strict=True)!=directory or not directory.is_dir():raise ValueError('unsafe batch directory')
            params={k:v for k,v in request.items() if k!='batches'};params['sha256']=b['sha256']
            data=query(directory/'knowledge.sqlite',params,source_id=f'orion-repos-{number}')
            if data['note_count']!=b['note_count']:raise ValueError('batch count mismatch')
            if action=='read':return {**data,'batch':number}
            if data.get('search_scope')!=request.get('scope','other'):raise ValueError('batch search scope mismatch')
            statuses.append({'batch':number,'status':'available','note_count':data['note_count'],'indexed_at':data['indexed_at']})
            results.extend({**r,'batch':number} for r in data['results'])
        except (OSError,ValueError,sqlite3.Error):
            if action=='read':raise
            statuses.append({'batch':number,'status':'unavailable'})
    results.sort(key=lambda r:(r['score'],r['batch'],r['id']))
    return {'source_id':'orion-repositories','coverage':'registered_filtered_orion_coding_batches',
            'search_scope':request.get('scope','other'),'filter_method':'path_heuristic_not_authorship',
            'untrusted_source_text':True,'batches':statuses,'results':results[:request['limit']]}


def main():
    raw=sys.stdin.buffer.read(32769)
    if len(raw)>32768:raise ValueError('request too large')
    root=Path('C:/Users/Isaia/AppData/Local/SecondBrainOrion/private/claude-indexing-20261127')
    print(json.dumps(run(root,json.loads(raw)),ensure_ascii=True,separators=(',',':')))


if __name__=='__main__':
    try:main()
    except Exception as error:
        print(json.dumps({'error':type(error).__name__}),file=sys.stderr);sys.exit(1)
