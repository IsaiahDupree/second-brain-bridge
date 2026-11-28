#!/usr/bin/env python3
"""Add a dated memory snapshot and its resolvable wikilinks to a private vault.

Generated notes carry titles, source paths and link evidence; original note
bodies remain in the private snapshot reader. Ambiguous and unresolved targets
are counted rather than guessed. Source link syntax can occur in quoted/code
text, so edges are labeled syntactic references, not semantic conclusions.
"""
from __future__ import annotations
import argparse,datetime,hashlib,io,json,re,sqlite3,tarfile
from pathlib import Path,PurePosixPath
from urllib.parse import quote
from enrich_obsidian_conversations import clean,entries_from_tar,sha,HEX

LINK=re.compile(r'\[\[([^\[\]\r\n]{1,1000})\]\]')
MAX_FILES=10000
MAX_BYTES=128*1024*1024


def safe_rel(value):
    if not isinstance(value,str) or not value or len(value)>4096 or '\\' in value or '\x00' in value:
        return False
    p=PurePosixPath(value)
    return not p.is_absolute() and p.as_posix()==value and all(x not in ('','.','..') for x in p.parts) and p.suffix.lower() in ('.md','.markdown','.txt')


def build(base:Path,memory:Path,output:Path,base_hash:str,memory_hash:str)->dict:
    if any(not p.is_absolute() or p.is_symlink() or not p.is_file() for p in (base,memory)):
        raise ValueError('inputs must be regular absolute files')
    if not HEX.fullmatch(base_hash) or not HEX.fullmatch(memory_hash) or sha(base)!=base_hash or sha(memory)!=memory_hash:
        raise ValueError('source hash mismatch')
    if not output.is_absolute() or output.exists() or not output.parent.is_dir():raise ValueError('output must be new and absolute')
    entries=entries_from_tar(base);folded={x.casefold() for x in entries};total=sum(map(len,entries.values()))
    if any(x.startswith('Second Brain Projection/Memory Snapshot/') for x in entries):raise ValueError('memory namespace already exists')
    db=sqlite3.connect(f'file:{memory.as_posix()}?mode=ro',uri=True)
    try:
        if db.execute('PRAGMA quick_check').fetchone()[0]!='ok':raise ValueError('memory snapshot integrity failed')
        meta=dict(db.execute('SELECT key,value FROM metadata'));indexed_at=meta.get('indexed_at')
        if not indexed_at:raise ValueError('snapshot timestamp missing')
        datetime.datetime.fromisoformat(indexed_at.replace('Z','+00:00'))
        rows=db.execute('SELECT rel,title,text FROM notes ORDER BY rel').fetchall()
    finally:db.close()
    if not rows or len(rows)>MAX_FILES:raise ValueError('snapshot count invalid')
    counts={'memory_source_notes':len(rows),'memory_nodes':0,'skipped_paths':0,'folder_hubs':0,'resolved_unique_edges':0,'resolved_link_occurrences':0,'ambiguous_link_occurrences':0,'unresolved_link_occurrences':0}
    nodes={};paths={};names={}
    for rel,title,text in rows:
        if not safe_rel(rel) or not isinstance(title,str) or not isinstance(text,str):counts['skipped_paths']+=1;continue
        key=hashlib.sha256(rel.encode('utf-8')).hexdigest()[:24]
        graph=f'Second Brain Projection/Memory Snapshot/Notes/Memory {clean(title,55)} {key}'
        nodes[rel]={'target':graph,'title':clean(title,100),'text':text,'folder':rel.split('/')[0] if '/' in rel else '(root)'}
        without=str(PurePosixPath(rel).with_suffix('')).casefold()
        paths.setdefault(without,[]).append(rel);names.setdefault(PurePosixPath(rel).stem.casefold(),[]).append(rel)
    if not nodes:raise ValueError('snapshot contains no representable notes')
    def add(name,text):
        nonlocal total
        data=text.encode('utf-8');key=name.casefold()
        if key in folded or len(data)>4*1024*1024 or len(entries)>=MAX_FILES or total+len(data)>MAX_BYTES:raise ValueError('projection collision or size limit')
        folded.add(key);entries[name]=data;total+=len(data)
    folders={}
    for rel,node in nodes.items():
        folder=node['folder'];groupid=hashlib.sha256(folder.encode()).hexdigest()[:12]
        hub=f'Second Brain Projection/Memory Snapshot/Folders/Memory folder {clean(folder,55)} {groupid}'
        folders.setdefault((folder,hub),[]).append(node['target'])
        resolved=set()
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
        source='http://127.0.0.1:8842/?memory='+quote(rel,safe='')
        body=f'# {node["title"]}\n\nDated memory snapshot indexed {indexed_at}; the source drive may be offline.\n\n[Read this snapshot note]({source})\n\n[[{hub}|Memory folder]]\n'
        if resolved:
            body+='\n## Resolved original wikilinks\n\nThese are uniquely resolved syntactic references found in the recorded note, including possible quoted or code text. They are not verified semantic claims.\n\n'
            body+=''.join(f'- [[{nodes[x]["target"]}]]\n' for x in sorted(resolved))
        add(node['target']+'.md',body);counts['memory_nodes']+=1
    for (folder,hub),members in folders.items():
        body=f'# Memory folder {clean(folder)}\n\nTop-level folder membership in the dated memory snapshot.\n\n[[Second Brain Projection/Memory Snapshot/Memory Snapshot|Memory Snapshot]]\n\n'+''.join(f'- [[{x}]]\n' for x in sorted(members))
        add(hub+'.md',body);counts['folder_hubs']+=1
    body=f'# Memory Snapshot\n\nSnapshot indexed {indexed_at}. The original vault may be offline; this is not a current inventory. Folder links are membership, and note links reflect recorded wikilink syntax.\n\nThe global graph initially filters out the large memory layer for responsiveness. Open a folder or note and use Local Graph, or remove the graph filter to show the full layer.\n\n[[Second Brain Projection]]\n\n'+''.join(f'- [[{hub}|{clean(folder)}]]\n' for folder,hub in sorted(folders))
    add('Second Brain Projection/Memory Snapshot/Memory Snapshot.md',body)
    entries['Second Brain Projection.md']+=b'\n## Memory snapshot\n\n- [[Second Brain Projection/Memory Snapshot/Memory Snapshot|Memory Snapshot]]\n'
    manifest=hashlib.sha256()
    try:
        with output.open('xb') as f:
            with tarfile.open(fileobj=f,mode='w:gz') as tar:
                for name,data in sorted(entries.items()):
                    info=tarfile.TarInfo(name);info.size=len(data);info.mode=0o600;info.mtime=int(output.stat().st_mtime)
                    tar.addfile(info,io.BytesIO(data));manifest.update(json.dumps([name,hashlib.sha256(data).hexdigest()],ensure_ascii=False,separators=(',',':')).encode()+b'\n')
    except BaseException:
        output.unlink(missing_ok=True);raise
    return {'counts':counts,'files':len(entries),'indexed_at':indexed_at,'manifest_sha256':manifest.hexdigest(),'archive_sha256':sha(output),'coverage':'dated_memory_snapshot_syntactic_links_not_full_vault'}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base',type=Path,required=True);p.add_argument('--memory',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--base-sha256',required=True);p.add_argument('--memory-sha256',required=True)
    a=p.parse_args();print(json.dumps(build(a.base,a.memory,a.output,a.base_sha256,a.memory_sha256)))
