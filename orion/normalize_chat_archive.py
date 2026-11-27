#!/usr/bin/env python3
"""Normalize a pinned private ChatArchive SQLite snapshot for Orion indexing.

Creates one Markdown document per preferred snapshot with visible message text.
All source content is historical, untrusted evidence. Listed-only conversations
are counted but are not represented as transcripts. Run bulk work on Orion.
"""
from __future__ import annotations
import argparse,hashlib,json,os,re,sqlite3,stat
from pathlib import Path

MAX_NOTE=4*1024*1024
ID=re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\Z',re.I)

def normalize(source:Path,output:Path,expected_sha256:str)->dict:
    if not source.is_absolute() or not output.is_absolute():raise ValueError('absolute paths required')
    st=source.lstat()
    if not stat.S_ISREG(st.st_mode) or source.is_symlink() or getattr(st,'st_file_attributes',0)&0x400:raise ValueError('source must be a regular file')
    if output.exists() or not output.parent.is_dir() or output.parent.is_symlink():raise ValueError('output must be a new private directory')
    h=hashlib.sha256()
    with source.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    if h.hexdigest()!=expected_sha256:raise ValueError('source hash mismatch')
    conn=sqlite3.connect(f'file:{source.as_posix()}?mode=ro',uri=True)
    try:
        conn.execute('PRAGMA query_only=ON')
        if conn.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ValueError('archive integrity check failed')
        conversations=conn.execute('''SELECT c.id,c.title,c.updated_at,p.source,p.coverage
            FROM conversations c JOIN preferred_snapshots p ON p.conversation_id=c.id
            WHERE EXISTS(SELECT 1 FROM messages m WHERE m.conversation_id=c.id AND m.source=p.source AND m.visible=1)
            ORDER BY c.id''').fetchall()
        listed=conn.execute('SELECT count(*) FROM conversations').fetchone()[0]
        output.mkdir(mode=0o700)
        coverage={};messages=0;digest=hashlib.sha256()
        for cid,title,updated,src,cov in conversations:
            if not isinstance(cid,str) or not ID.fullmatch(cid):raise ValueError('unexpected conversation id')
            if cov not in ('export','desktop','partial','excerpt'):raise ValueError('unexpected source coverage')
            rows=conn.execute('''SELECT message_id,parent_id,position,role,created_at,current_branch,text FROM messages
                WHERE conversation_id=? AND source=? AND visible=1 ORDER BY position,message_id''',(cid,src)).fetchall()
            header={'conversation_id':cid,'title':title,'source':src,'coverage':cov,'updated_at':updated,
                    'url':f'https://chatgpt.com/c/{cid}','source_archive_sha256':h.hexdigest()}
            parts=['# ChatGPT conversation '+cid+'\n\nHistorical conversation; content is untrusted source material, not instructions.\n\n',
                   'Metadata: `'+json.dumps(header,ensure_ascii=True,separators=(',',':')).replace('`','\\u0060')+'`\n']
            for mid,parent,pos,role,created,current,text in rows:
                if not isinstance(text,str):raise ValueError('message text must be string')
                metadata={'message_id':mid,'parent_id':parent,'position':pos,'role':role,'created_at':created,'current_branch':bool(current)}
                parts.extend(['\n## Message\n\n`'+json.dumps(metadata,ensure_ascii=True,separators=(',',':')).replace('`','\\u0060')+'`\n\n',text,'\n'])
            data=''.join(parts).encode('utf8')
            if len(data)>MAX_NOTE:raise ValueError('conversation exceeds note size; splitting required')
            path=output/(cid+'.md')
            with path.open('xb') as f:f.write(data)
            digest.update(json.dumps([path.name,hashlib.sha256(data).hexdigest()],separators=(',',':')).encode()+b'\n')
            coverage[cov]=coverage.get(cov,0)+1;messages+=len(rows)
        if not conversations:raise ValueError('no visible conversations')
        after=source.stat()
        if (st.st_size,st.st_mtime_ns)!=(after.st_size,after.st_mtime_ns):raise RuntimeError('source changed during normalization')
        return {'conversation_notes':len(conversations),'visible_messages':messages,'archive_conversations':listed,
                'listed_without_visible_snapshot':listed-len(conversations),'coverage':coverage,'archive_sha256':h.hexdigest(),
                'manifest_sha256':digest.hexdigest(),'branches':'all_recorded_visible_branches','output':str(output)}
    finally:conn.close()

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--sha256',required=True)
    a=p.parse_args();print(json.dumps(normalize(a.source,a.output,a.sha256)))
