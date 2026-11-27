#!/usr/bin/env python3
"""Add source-linked conversation nodes to a dated private Obsidian projection.

Only titles, IDs, paths and relationship evidence are copied into graph notes;
conversation bodies stay in their indexed sources. Conversation-to-note links
mean the note's unique filename appeared exactly in recorded conversation text,
not that the connection has been semantically verified.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import sqlite3
import tarfile
from urllib.parse import quote

UUID = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\Z', re.I)
CODE_ID = re.compile(r'(?:orion-[a-f0-9]{24}|mac-[a-f0-9]{24}-part-\d{5})\Z')
HEX = re.compile(r'[a-f0-9]{64}\Z')
MAX_TOTAL = 64 * 1024 * 1024
MAX_NOTES = 5000


def sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def clean(value: str, limit: int = 70) -> str:
    value = re.sub(r'[^A-Za-z0-9 _.-]+', ' ', str(value))
    value = ' '.join(value.split()).strip(' .')
    return value[:limit].strip(' .') or 'Untitled'


def entries_from_tar(path: Path) -> dict[str, bytes]:
    entries = {}
    with tarfile.open(path, 'r:') as archive:
        for item in archive:
            p = PurePosixPath(item.name)
            if (not item.isfile() or p.is_absolute() or '\\' in item.name or ':' in item.name or
                any(part in ('', '.', '..') or part.startswith('.') for part in p.parts) or item.size > 4*1024*1024):
                raise ValueError('unsafe projection member')
            if item.name.casefold() in {name.casefold() for name in entries}:
                raise ValueError('duplicate projection member')
            f = archive.extractfile(item)
            data = f.read(item.size + 1) if f else b''
            if len(data) != item.size:
                raise ValueError('projection member size mismatch')
            entries[item.name] = data
            if len(entries) > MAX_NOTES or sum(map(len, entries.values())) > MAX_TOTAL:
                raise ValueError('projection exceeds limits')
    if 'Second Brain Projection.md' not in entries:
        raise ValueError('projection hub missing')
    return entries


def source_rows(path: Path, source_id: str):
    db = sqlite3.connect(f'file:{path.as_posix()}?mode=ro', uri=True)
    try:
        if db.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
            raise ValueError('source index integrity failed')
        metadata = dict(db.execute('SELECT key,value FROM metadata'))
        if metadata.get('format') != 'orion-fts-v1' or metadata.get('source_id') != source_id:
            raise ValueError('source index identity mismatch')
        count = 0
        for rel, text in db.execute('SELECT rel,text FROM notes ORDER BY rel'):
            count += 1
            if count > MAX_NOTES or not isinstance(text, str) or len(text.encode('utf-8')) > 4*1024*1024:
                raise ValueError('source note exceeds limits')
            match = re.search(r'^Metadata: `(.+)`\r?$', text, re.M)
            if not match:
                raise ValueError('source metadata missing')
            yield rel, json.loads(match.group(1)), text
        if count != int(metadata['note_count']):
            raise ValueError('source count mismatch')
    finally:
        db.close()


def build(base: Path, chat: Path, mac: Path, orion: Path, output: Path, hashes: dict[str,str]) -> dict:
    inputs = {'base':base, 'chat':chat, 'mac':mac, 'orion':orion}
    if any(not p.is_absolute() or p.is_symlink() or not p.is_file() for p in inputs.values()):
        raise ValueError('input paths must be regular absolute files')
    if set(hashes) != set(inputs) or any(not HEX.fullmatch(hashes[k]) or sha(p) != hashes[k] for k,p in inputs.items()):
        raise ValueError('input hash mismatch')
    if not output.is_absolute() or output.exists() or not output.parent.is_dir():
        raise ValueError('output must be a new absolute file')
    entries = entries_from_tar(base)
    folded = {name.casefold() for name in entries}
    counts = {'chatgpt':0,'claude_mac_sessions':0,'claude_orion_sessions':0,'claude_parts_combined':0,'project_hubs':0,'exact_name_mentions':0}
    # Match only unique, multiword existing note filenames. The graph explicitly
    # labels these edges as exact text mentions and never as proven semantics.
    titles = {}
    for name in entries:
        if not name.endswith('.md') or name.startswith('Second Brain Projection/') or name == 'Second Brain Projection.md':
            continue
        stem = PurePosixPath(name).stem
        if len(stem) < 12 or len(stem.split()) < 2 or any(c in name for c in '[]|#^'):
            continue
        titles.setdefault(stem.casefold(), []).append((stem, str(PurePosixPath(name).with_suffix(''))))
    patterns = [(re.compile(r'(?<!\w)' + re.escape(items[0][0]) + r'(?!\w)', re.I), items[0][1]) for items in titles.values() if len(items) == 1]
    def add(name: str, text: str):
        path = PurePosixPath(name)
        if path.is_absolute() or '\\' in name or ':' in name or any(x in ('', '.', '..') or x.startswith('.') for x in path.parts):
            raise ValueError('unsafe generated path')
        if name.casefold() in folded:
            raise ValueError('generated path collision')
        folded.add(name.casefold());entries[name] = text.encode('utf-8')
        if len(entries) > MAX_NOTES or sum(map(len,entries.values())) > MAX_TOTAL:
            raise ValueError('enriched projection exceeds limits')
    def mentions(text: str):
        body = re.split(r'^## (?:Message|User|Assistant)\s*$', text, maxsplit=1, flags=re.M)
        if len(body) < 2:
            return []
        return [target for pattern,target in patterns if pattern.search(body[1])][:12]
    def suffix_links(targets):
        if not targets:return ''
        counts['exact_name_mentions'] += len(targets)
        return '\n## Exact note-name mentions\n\nThese links indicate that the note filename appears in recorded text; they are not verified semantic relationships.\n\n' + ''.join(f'- [[{target}]]\n' for target in targets)
    hubs = {'ChatGPT Archive':[], 'Claude Code Mac':[], 'Claude Code Orion':[]}
    project_groups = {}
    for rel, meta, text in source_rows(chat,'chatgpt-archive'):
        cid=meta.get('conversation_id','')
        if not UUID.fullmatch(cid) or rel != cid+'.md' or meta.get('coverage') not in ('desktop','partial','excerpt','export') or not isinstance(meta.get('title'),str):
            raise ValueError('invalid ChatGPT conversation metadata')
        title=clean(meta['title']); name=f'Second Brain Projection/Conversations/ChatGPT/{title} {cid}.md'
        link='http://127.0.0.1:8842/?conversation='+quote(cid,safe='')
        contents=f'# {title}\n\nChatGPT archive snapshot. Coverage: {meta["coverage"]}. The source can be partial.\n\n[Read the archived conversation]({link})\n\n[[Second Brain Projection/Conversations/ChatGPT Archive|ChatGPT Archive]]\n'
        add(name,contents+suffix_links(mentions(text)));hubs['ChatGPT Archive'].append(str(PurePosixPath(name).with_suffix('')));counts['chatgpt']+=1
    for source_id, label, machine in [('claude-code-mac','Claude Code Mac','mac'),('claude-code-orion','Claude Code Orion','orion')]:
        seen = {}
        for rel, meta, text in source_rows(inputs[machine],source_id):
            note_id=PurePosixPath(rel).stem
            if not CODE_ID.fullmatch(note_id) or meta.get('machine')!=machine or meta.get('source_type')!='claude_code_jsonl' or not HEX.fullmatch(meta.get('source_sha256','')):
                raise ValueError('invalid Claude Code session metadata')
            path=meta.get('source_relative_path')
            if not isinstance(path,str) or len(path)>1000 or any(p in ('','.','..') or '\\' in p for p in path.split('/')):
                raise ValueError('invalid Claude Code source path')
            key=meta.get('session_id') if machine=='mac' else note_id[6:]
            if not isinstance(key,str) or not re.fullmatch('[a-f0-9]{24}',key):raise ValueError('invalid session identity')
            if machine=='mac' and (note_id != f'mac-{key}-part-{int(meta.get("part",0)):05d}' or type(meta.get('parts')) is not int or not 1<=meta['part']<=meta['parts']<=10000):
                raise ValueError('invalid session part')
            group=path.split('/')[0] if '/' in path else 'root'; group_id=hashlib.sha256((machine+'\0'+group).encode()).hexdigest()[:12]
            if key not in seen:
                project=f'Second Brain Projection/Conversations/Projects/{machine} {clean(group,60)} {group_id}'
                title=f'{machine.title()} {clean(group,50)} {key}'
                name=f'Second Brain Projection/Conversations/{label}/{title}.md'
                seen[key]={'name':name,'title':title,'project':project,'first':note_id,'targets':set(),'group':group}
                project_groups.setdefault((label,project,group),[]).append(str(PurePosixPath(name).with_suffix('')))
            elif seen[key]['group'] != group:
                raise ValueError('inconsistent session project')
            seen[key]['targets'].update(mentions(text))
            if machine=='mac' and meta['part']==1:seen[key]['first']=note_id
            counts['claude_parts_combined']+=1
        for item in seen.values():
            link='http://127.0.0.1:8842/?session='+quote(item['first'],safe='')
            body=f'# {item["title"]}\n\nClaude Code local session snapshot. The project group is derived from the recorded source folder. Tool output, thinking and hosted Claude chats are excluded.\n\n[Read the indexed session]({link})\n\n[[{item["project"]}|Project sessions]]\n'
            add(item['name'],body+suffix_links(sorted(item['targets'])[:12]))
            hubs[label].append(item['project'])
            counts['claude_mac_sessions' if machine=='mac' else 'claude_orion_sessions']+=1
    for (label,project,group), members in project_groups.items():
        add(project+'.md',f'# {clean(group)}\n\nClaude Code project-folder membership from a dated snapshot.\n\n[[Second Brain Projection/Conversations/{label}|{label}]]\n\n'+''.join(f'- [[{x}]]\n' for x in sorted(members)))
        counts['project_hubs']+=1
    for label, members in hubs.items():
        add(f'Second Brain Projection/Conversations/{label}.md',f'# {label}\n\nDated indexed-source membership; not complete conversation history.\n\n[[Second Brain Projection]]\n\n'+''.join(f'- [[{x}]]\n' for x in sorted(set(members))))
    entries['Second Brain Projection.md'] += ('\n## Conversation sources\n\nThese are dated indexes, with explicitly limited coverage.\n\n'+''.join(f'- [[Second Brain Projection/Conversations/{x}|{x}]]\n' for x in hubs)).encode()
    manifest=hashlib.sha256()
    try:
        with output.open('xb') as f:
            with tarfile.open(fileobj=f,mode='w') as tar:
                for name,data in sorted(entries.items()):
                    info=tarfile.TarInfo(name);info.size=len(data);info.mode=0o600;info.mtime=int(output.stat().st_mtime)
                    tar.addfile(info,io.BytesIO(data))
                    manifest.update(json.dumps([name,hashlib.sha256(data).hexdigest()],ensure_ascii=False,separators=(',',':')).encode()+b'\n')
    except BaseException:
        output.unlink(missing_ok=True);raise
    return {'counts':counts,'files':len(entries),'manifest_sha256':manifest.hexdigest(),'archive_sha256':sha(output),'coverage':'dated_partial_conversation_and_note_projection'}


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ('base','chat','mac','orion','output'):parser.add_argument('--'+key,type=Path,required=True)
    for key in ('base','chat','mac','orion'):parser.add_argument('--'+key+'-sha256',required=True)
    a=parser.parse_args();print(json.dumps(build(a.base,a.chat,a.mac,a.orion,a.output,{k:getattr(a,k+'_sha256') for k in ('base','chat','mac','orion')})))
