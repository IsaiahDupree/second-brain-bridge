#!/usr/bin/env python3
"""Independently verify every selected engineering-book page and its source."""
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3

from query_engineering_books import source_meta


def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for data in iter(lambda:f.read(1024*1024),b''):h.update(data)
    return h.hexdigest()


def verify(index,manifest,coverage,index_sha,manifest_sha):
    for path in (index,manifest,coverage):
        if not path.is_absolute() or not path.is_file() or path.is_symlink() or path.resolve(strict=True)!=path:raise ValueError('unsafe artifact')
    if sha(index)!=index_sha or sha(manifest)!=manifest_sha or manifest.stat().st_size>65536 or coverage.stat().st_size>65536:raise ValueError('artifact pin mismatch')
    source=json.loads(manifest.read_text(encoding='utf8'));summary=json.loads(coverage.read_text(encoding='utf8'))
    docs=source.get('documents');records=summary.get('documents');counts=summary.get('counts')
    if source.get('format')!='orion-engineering-books-v1' or summary.get('format')!='orion-engineering-book-index-v1' or summary.get('source_manifest_sha256')!=manifest_sha or summary.get('index_sha256')!=index_sha or not isinstance(docs,list) or not isinstance(records,list) or not isinstance(counts,dict) or len(docs)!=len(records) or counts.get('documents')!=len(docs):raise ValueError('coverage identity mismatch')
    by_sha={d['sha256']:d for d in docs};by_record={d['sha256']:d for d in records}
    if len(by_sha)!=len(docs) or set(by_sha)!=set(by_record):raise ValueError('duplicate book sources')
    for digest,d in by_sha.items():
        record=by_record[digest]
        if record.get('source_path')!=d.get('source_path') or record.get('status')!='ok' or type(record.get('pages')) is not int or not 1<=record['pages']<=2000:raise ValueError('invalid document coverage')
    db=sqlite3.connect(index.as_uri()+'?mode=ro',uri=True)
    try:
        db.execute('PRAGMA query_only=ON');db.execute('PRAGMA trusted_schema=OFF')
        if db.execute('PRAGMA quick_check').fetchone()!=('ok',):raise ValueError('index integrity')
        metadata=dict(db.execute('SELECT key,value FROM metadata'))
        if metadata.get('format')!='orion-fts-v1' or metadata.get('source_id')!='engineering-book-pages' or metadata.get('indexed_at')!=summary.get('indexed_at') or int(metadata.get('lossy_notes','-1'))!=0:raise ValueError('index identity')
        observed={k:set() for k in by_sha};statuses={'text_extracted':0,'empty_or_image_only':0,'extraction_failed':0};total=0
        for rel,digest,text in db.execute('SELECT rel,sha256,text FROM notes ORDER BY rel'):
            if not rel.endswith('.md') or hashlib.sha256(text.encode('utf8')).hexdigest()!=digest:raise ValueError('page text hash mismatch')
            item=source_meta(rel[:-3],text[:65536]);doc=by_sha.get(item['source_sha256']);record=by_record.get(item['source_sha256'])
            if not doc or item['source_path']!=doc['source_path'] or item['document_pages']!=record['pages'] or item['page'] in observed[item['source_sha256']]:raise ValueError('page provenance mismatch')
            observed[item['source_sha256']].add(item['page']);statuses[item['extraction_status']]+=1;total+=1
        if any(values!=set(range(1,by_record[key]['pages']+1)) for key,values in observed.items()):raise ValueError('missing pages')
        if (total!=int(metadata['note_count']) or total!=counts.get('pages') or statuses['text_extracted']!=counts.get('text_pages')
                or statuses['empty_or_image_only']!=counts.get('empty_pages') or statuses['extraction_failed']!=counts.get('failed_pages') or counts.get('failed_documents')!=0):raise ValueError('page counts mismatch')
    finally:db.close()
    if sha(index)!=index_sha or sha(manifest)!=manifest_sha:raise ValueError('artifact changed during verification')
    return {'verified':True,'index_sha256':index_sha,'source_manifest_sha256':manifest_sha,'indexed_at':metadata['indexed_at'],'counts':counts,'documents':records}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('index','manifest','coverage'):p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--index-sha256',required=True);p.add_argument('--manifest-sha256',required=True)
    a=p.parse_args();print(json.dumps(verify(a.index,a.manifest,a.coverage,a.index_sha256,a.manifest_sha256)),flush=True)
