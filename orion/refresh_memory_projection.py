#!/usr/bin/env python3
"""Replace a generated graph's old memory layer with a verified Orion snapshot.

The input is a pinned generated archive, never a live vault. Only paths, titles,
source pointers and uniquely resolved written wikilinks enter the graph; note
bodies stay in the private index. Links are syntactic evidence, not claims.
"""
import argparse
from collections import defaultdict
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import sqlite3
import tarfile
import time

from enrich_obsidian_conversations import clean, sha
from enrich_obsidian_repositories import base_entries, MAX_ENTRIES, MAX_TOTAL
from query_live_memory import source_meta, MARKER

HEX=re.compile(r'[a-f0-9]{64}\Z');LINK=re.compile(r'\[\[([^\[\]\r\n]{1,1000})\]\]')
PREFIX='Second Brain Projection/Memory Snapshot'
ROOT_LINK=f'[[{PREFIX}/Memory Snapshot|Memory Snapshot]]'


def build(base: Path, memory: Path, output: Path, base_hash: str, memory_hash: str) -> dict:
    if any(not p.is_absolute() or p.is_symlink() or not p.is_file() for p in (base,memory)) or not HEX.fullmatch(base_hash or '') or not HEX.fullmatch(memory_hash or '') or sha(base)!=base_hash or sha(memory)!=memory_hash:
        raise ValueError('invalid input or hash mismatch')
    if not output.is_absolute() or output.exists() or output.is_symlink() or not output.parent.is_dir() or output.parent.is_symlink():raise ValueError('output must be new')
    entries=base_entries(base);root=entries['Second Brain Projection.md']
    if root.count(ROOT_LINK.encode())!=1:raise ValueError('unexpected existing memory root link')
    old=[x for x in entries if x.startswith(PREFIX+'/')]
    if not old or PREFIX+'/Memory Snapshot.md' not in entries:raise ValueError('old memory layer is missing')
    for name,data in entries.items():
        if name not in old and name!='Second Brain Projection.md' and ('[['+PREFIX+'/').encode() in data:
            raise ValueError('external generated link to old memory layer requires reconciliation')
    for name in old:del entries[name]
    folded={x.casefold() for x in entries};total=sum(map(len,entries.values()))
    db=sqlite3.connect(memory.as_uri()+'?mode=ro',uri=True)
    try:
        db.execute('PRAGMA query_only=ON');db.execute('PRAGMA trusted_schema=OFF')
        if db.execute('PRAGMA quick_check').fetchone()!=('ok',):raise ValueError('memory index integrity')
        meta=dict(db.execute('SELECT key,value FROM metadata'))
        if meta.get('format')!='orion-fts-v1' or meta.get('source_id')!='memory-vault-live' or not meta.get('indexed_at'):raise ValueError('memory index identity')
        rows=db.execute('SELECT rel,text FROM notes ORDER BY rel').fetchall()
    finally:db.close()
    if not rows or len(rows)>100000 or len(rows)!=int(meta.get('note_count','-1')):raise ValueError('memory index count')
    nodes={};paths=defaultdict(list);names=defaultdict(list)
    for identifier,text in rows:
        source=source_meta(identifier,text[:65536]);rel=source['source_relative_path']
        if MARKER not in text[:65536] or PurePosixPath(rel).suffix.lower() not in ('.md','.markdown','.txt') or rel in nodes:raise ValueError('invalid source content or path')
        body=text.split(MARKER,1)[1]
        title=next((x[2:].strip() for x in body.splitlines() if x.startswith('# ') and x[2:].strip()),PurePosixPath(rel).stem)
        target=f'{PREFIX}/Notes/Memory {clean(title,55)} {identifier[:24]}'
        nodes[rel]={'target':target,'title':clean(title,100),'text':body,'id':identifier[:-3],'folder':rel.split('/')[0] if '/' in rel else '(root)'}
        paths[str(PurePosixPath(rel).with_suffix('')).casefold()].append(rel);names[PurePosixPath(rel).stem.casefold()].append(rel)
    counts={'memory_source_notes':len(rows),'memory_nodes':0,'folder_hubs':0,'resolved_unique_edges':0,'resolved_link_occurrences':0,'ambiguous_link_occurrences':0,'unresolved_link_occurrences':0,'replaced_old_files':len(old)}
    def add(name,text):
        nonlocal total
        data=text.encode('utf8')
        if name.casefold() in folded or len(data)>4*1024*1024 or len(entries)>=MAX_ENTRIES or total+len(data)>MAX_TOTAL:raise ValueError('graph collision or limit')
        entries[name]=data;folded.add(name.casefold());total+=len(data)
    folders=defaultdict(list)
    for rel,node in nodes.items():
        folder=node['folder'];hub=f'{PREFIX}/Folders/Memory folder {clean(folder,55)} {hashlib.sha256(folder.encode()).hexdigest()[:12]}'
        folders[(folder,hub)].append(node['target']);resolved=set()
        for match in LINK.finditer(node['text']):
            target=match.group(1).split('|',1)[0].split('#',1)[0].strip()
            if not target or '\\' in target or target.startswith('/') or any(x in ('.','..') for x in target.split('/')):
                counts['unresolved_link_occurrences']+=1;continue
            candidate=str(PurePosixPath(target).with_suffix('')) if PurePosixPath(target).suffix.lower() in ('.md','.markdown','.txt') else target
            matches=paths.get(candidate.casefold(),[]) if '/' in candidate else names.get(candidate.casefold(),[])
            if len(matches)==1:resolved.add(matches[0]);counts['resolved_link_occurrences']+=1
            elif len(matches)>1:counts['ambiguous_link_occurrences']+=1
            else:counts['unresolved_link_occurrences']+=1
        counts['resolved_unique_edges']+=len(resolved)
        body=f'# {node["title"]}\n\nFiltered Orion memory snapshot indexed {meta["indexed_at"]}; the source may have changed.\n\n[Read this snapshot note](http://127.0.0.1:8842/?orion_memory={node["id"]})\n\n[[{hub}|Memory folder]]\n'
        if resolved:
            body+='\n## Resolved original wikilinks\n\nThese uniquely resolved written references can include quoted or code text; they are not verified semantic claims.\n\n'
            body+=''.join(f'- [[{nodes[x]["target"]}]]\n' for x in sorted(resolved))
        add(node['target']+'.md',body);counts['memory_nodes']+=1
    for (folder,hub),members in folders.items():
        add(hub+'.md',f'# Memory folder {clean(folder)}\n\nFiltered snapshot membership, not a complete live inventory.\n\n[[{PREFIX}/Memory Snapshot|Memory Snapshot]]\n\n'+''.join(f'- [[{x}]]\n' for x in sorted(members)));counts['folder_hubs']+=1
    add(PREFIX+'/Memory Snapshot.md',f'# Memory Snapshot\n\nFiltered Orion snapshot indexed {meta["indexed_at"]}; files and links may be omitted or changed. Written links are syntactic evidence, not validated semantic relationships.\n\nThe overview graph filters this layer by default; use Local Graph or change the filter to explore it.\n\n[[Second Brain Projection]]\n\n'+''.join(f'- [[{hub}|{clean(folder)}]]\n' for folder,hub in sorted(folders)))
    if sha(base)!=base_hash or sha(memory)!=memory_hash:raise ValueError('source changed during projection')
    manifest=hashlib.sha256();created=False
    try:
        with output.open('xb') as f:
            created=True
            with tarfile.open(fileobj=f,mode='w:gz') as archive:
                for name,data in sorted(entries.items()):
                    info=tarfile.TarInfo(name);info.size=len(data);info.mode=0o600;info.mtime=int(time.time())
                    archive.addfile(info,io.BytesIO(data));manifest.update(json.dumps([name,hashlib.sha256(data).hexdigest()],ensure_ascii=False,separators=(',',':')).encode()+b'\n')
    except BaseException:
        if created:output.unlink(missing_ok=True)
        raise
    return {'counts':counts,'files':len(entries),'indexed_at':meta['indexed_at'],'manifest_sha256':manifest.hexdigest(),'archive_sha256':sha(output),'coverage':'filtered_memory_snapshot_syntactic_links_not_full_vault'}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base',type=Path,required=True);p.add_argument('--memory',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--base-sha256',required=True);p.add_argument('--memory-sha256',required=True)
    a=p.parse_args();print(json.dumps(build(a.base,a.memory,a.output,a.base_sha256,a.memory_sha256)),flush=True)
