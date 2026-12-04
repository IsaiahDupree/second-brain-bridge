#!/usr/bin/env python3
"""Build compact Obsidian book nodes with links to verified indexed pages."""
import argparse
import datetime
import hashlib
import io
import json
from pathlib import Path
import re
import sqlite3
import tarfile
import zipfile

from build_index import build as build_index
from extract_vault_stage import extract
from query_engineering_books import source_meta
from verify_engineering_books import verify


def safe(value,limit=100):
    return re.sub(r'\s+',' ',re.sub(r'[^A-Za-z0-9 _.-]',' ',str(value))).strip()[:limit].strip() or 'Engineering book'


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--source-id',required=True,choices=['engineering-book-graph'])
    a=p.parse_args()
    if a.output.name!='knowledge.sqlite' or a.output.exists():raise ValueError('new worker output required')
    with zipfile.ZipFile(__loader__.archive) as z:pins=json.loads(z.read('graph-pins.json'))
    index=a.source/'books.sqlite';manifest=a.source/'manifest.json';coverage=a.source/'coverage.json';links=a.source/'candidate-links.json'
    if hashlib.sha256(coverage.read_bytes()).hexdigest()!=pins['coverage'] or hashlib.sha256(links.read_bytes()).hexdigest()!=pins['links']:raise ValueError('graph input pin mismatch')
    checked=verify(index,manifest,coverage,pins['index'],pins['manifest']);link_data=json.loads(links.read_text(encoding='utf8'))
    if not isinstance(link_data,dict) or not set(link_data).issubset({x['sha256'] for x in checked['documents']}):raise ValueError('candidate links do not match sources')
    for digest,item in link_data.items():
        path=item.get('path');candidate=item.get('candidate_id')
        if not isinstance(path,str) or not path.startswith('Second Brain Projection/Shared Agent Learnings/Candidates/') or any(x in path for x in ('\0','\r','\n','[',']','|','\\')) or '..' in path.split('/') or not re.fullmatch(r'[a-f0-9]{24}',candidate or '') or not path.endswith(candidate[:8]):raise ValueError('invalid candidate link')
    timestamp=datetime.datetime.fromisoformat(checked['indexed_at'].replace('Z','+00:00'))
    if timestamp.utcoffset() is None:raise ValueError('index timestamp lacks timezone')
    suffix=timestamp.astimezone(datetime.timezone.utc).strftime('%Y%m%d-%H%M%S')
    prefix=f'Second Brain Projection/Engineering Books {suffix}';root=prefix+'/Engineering Books'
    db=sqlite3.connect(index.as_uri()+'?mode=ro',uri=True)
    try:
        db.execute('PRAGMA query_only=ON');db.execute('PRAGMA trusted_schema=OFF')
        pages={d['sha256']:[] for d in checked['documents']}
        for rel,header in db.execute('SELECT rel,substr(text,1,8192) FROM notes ORDER BY rel'):
            if not rel.endswith('.md'):raise ValueError('invalid page file')
            item=source_meta(rel[:-3],header);pages[item['source_sha256']].append(item)
    finally:db.close()
    entries={};hub=['# Engineering Books','','Dated source-document membership. Page links open the current registered private Orion index; extracted text has no OCR.','','[[Second Brain Projection]]','[[Second Brain Projection/Engineering PDFs/Engineering PDFs|Earlier selected engineering PDFs]]','']
    for doc in sorted(checked['documents'],key=lambda x:x['source_path'].lower()):
        digest=doc['sha256'];label=safe(doc['source_path'].split('/')[-1].removesuffix('.pdf'),90);name=f'Book {safe(label,55)} {digest[:12]}'
        target=prefix+'/Documents/'+name;hub.append(f'- [[{target}|{label}]]')
        page_list=pages[digest]
        if len(page_list)!=doc['pages']:raise ValueError('page count changed')
        node=[f'# {label}','','Private Orion source-document snapshot.',f'Source: `{doc["source_path"]}`',f'Source SHA-256: `{digest}`',
              f'Indexed: {checked["indexed_at"]}',f'Pages: {len(page_list)}. Extracted text only; no OCR.','',f'[[{root}|Engineering Books]]']
        if digest in link_data:node.append(f'[[{link_data[digest]["path"]}|Claude source-map candidate (unverified)]]')
        node.extend(['','## Source pages',''])
        for item in page_list:
            n=item['page'];status=item['extraction_status'];notice='' if status=='text_extracted' else ' — '+status.replace('_',' ')
            node.append(f'- [Page {n}](http://127.0.0.1:8842/?pdf={digest}-p{n:04d}){notice}')
        entries[target+'.md']=('\n'.join(node)+'\n').encode('utf8')
    entries[root+'.md']=('\n'.join(hub)+'\n').encode('utf8')
    artifact=a.output.parent/'engineering-book-graph.tar.gz';digest=hashlib.sha256()
    with artifact.open('xb') as f:
        with tarfile.open(fileobj=f,mode='w:gz') as tar:
            for name,data in sorted(entries.items()):
                if len(data)>4*1024*1024:raise ValueError('graph note too large')
                info=tarfile.TarInfo(name);info.mode=0o600;info.size=len(data);info.mtime=int(timestamp.timestamp());tar.addfile(info,io.BytesIO(data))
                digest.update(json.dumps([name,hashlib.sha256(data).hexdigest()],ensure_ascii=False,separators=(',',':')).encode()+b'\n')
    artifact_sha=hashlib.sha256(artifact.read_bytes()).hexdigest();staged=a.output.parent.parent/'book-graph-index-source'
    extracted=extract(artifact,staged,artifact_sha);indexed=build_index(staged,a.output,a.source_id)
    if extracted['notes']!=len(entries) or int(indexed['note_count'])!=len(entries):raise ValueError('graph index mismatch')
    result={'format':'engineering-book-graph-v1','prefix':prefix,'index_sha256':pins['index'],'manifest_sha256':pins['manifest'],
            'indexed_at':checked['indexed_at'],'documents':len(checked['documents']),'page_links':checked['counts']['pages'],
            'text_pages':checked['counts']['text_pages'],'empty_pages':checked['counts']['empty_pages'],'failed_pages':checked['counts']['failed_pages'],
            'graph_files':len(entries),'archive_sha256':artifact_sha,'graph_manifest_sha256':digest.hexdigest(),'coverage':'document_membership_and_source_page_links_not_semantic_edges'}
    with (a.output.parent/'engineering-book-graph-coverage.json').open('x',encoding='utf8') as f:json.dump(result,f,sort_keys=True);f.write('\n')
    print(json.dumps(result),flush=True)


if __name__=='__main__':main()
