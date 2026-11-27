#!/usr/bin/env python3
"""Build a private, dated Obsidian projection from two staged Orion sources.

The projection contains copies, not authoritative editable notes. Existing
research links are preserved; generated links encode folder membership or
uniquely matched book names explicitly cited by a source note. It is a scoped
snapshot, not an inferred semantic graph.
"""
from __future__ import annotations
import argparse, datetime, hashlib, io, json, os, re, stat, tarfile
from pathlib import Path, PurePosixPath
from urllib.parse import quote

MAX_FILE = 4 * 1024 * 1024
MAX_FILES = 5000
MAX_BYTES = 50 * 1024 * 1024
COLLECTIONS = {
    'Trading Knowledge/books': 'Trading Book Summaries',
    'Trading Knowledge/strategies': 'Trading Strategy Notes',
    'Bug-Bounty-Knowledge/books': 'Security Book Summaries',
    'Bug-Bounty-Knowledge/techniques': 'Security Technique Notes',
}
def notice(source: str) -> str:
    # The clickable path names the live authoritative file on the Mac. This
    # vault is a dated copy, so that file may have changed or moved since.
    if not source.startswith('/') or '\n' in source or '\r' in source:
        raise ValueError('source path must be an absolute Mac path')
    return f'> Dated snapshot. [Open the original on the Mac](file://{quote(source, safe="/")}). Edits here do not update it.\n\n'

def add_notice(text: str, source: str) -> str:
    # Obsidian requires YAML frontmatter to be the first thing in the file.
    # Insert the notice after a real closing delimiter instead of corrupting it.
    match = re.match(r'\A---\r?\n.*?^---\s*\r?\n', text, re.MULTILINE | re.DOTALL)
    warning = notice(source)
    return text[:match.end()] + warning + text[match.end():] if match else warning + text

def checked_files(root: Path, exts: set[str]):
    if not root.is_absolute() or root.is_symlink() or not root.is_dir():
        raise ValueError('source must be an absolute, non-symlink directory')
    for current, dirs, files in os.walk(root, followlinks=False):
        base = Path(current)
        dirs.sort(); files.sort()
        for name in list(dirs):
            p = base / name
            if name.startswith('.'):
                dirs.remove(name)
            elif p.is_symlink() or getattr(p.lstat(), 'st_file_attributes', 0) & 0x400:
                raise ValueError('source directory is a link or reparse point')
        for name in files:
            p = base / name
            if name.startswith('.') or p.suffix.lower() not in exts:
                continue
            info = p.lstat()
            if p.is_symlink() or not stat.S_ISREG(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
                raise ValueError('source file is a link, reparse point or non-regular file')
            if info.st_size > MAX_FILE:
                raise ValueError('source file exceeds limit')
            raw = p.read_bytes()
            after = p.stat()
            if len(raw) != info.st_size or (info.st_size,info.st_mtime_ns) != (after.st_size,after.st_mtime_ns):
                raise ValueError('source changed during projection')
            yield p.relative_to(root).as_posix(), raw

def wiki_target(path: str) -> str:
    result = str(PurePosixPath(path).with_suffix(''))
    if any(c in result for c in '[]|#^') or '\n' in result or '\r' in result:
        raise ValueError('unsafe wiki target')
    return result

def build(research: Path, books: Path, output: Path, observed_at: str, mac_research: str, mac_books: str) -> dict:
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', observed_at):
        raise ValueError('date must be YYYY-MM-DD')
    datetime.date.fromisoformat(observed_at)
    if not output.is_absolute() or output.exists() or not output.parent.is_dir() or output.parent.is_symlink():
        raise ValueError('output must be a new file beneath a real directory')
    entries: dict[str, bytes] = {}
    folded: set[str] = set()
    counts = {'research_markdown': 0, 'research_text': 0, 'book_notes': 0, 'research_lossy': 0, 'matched_book_citations': 0}
    memberships: dict[str, list[str]] = {category: [] for category in COLLECTIONS.values()}
    book_titles: dict[tuple[str,str], list[str]] = {}
    book_mentions: list[tuple[str,str,list[str]]] = []
    def normalize_title(value: str) -> str:
        return ' '.join(value.casefold().split())
    def add(name: str, content: bytes):
        path = PurePosixPath(name)
        if path.is_absolute() or '\\' in name or ':' in name or any(p in ('', '.', '..') or p.startswith('.') for p in path.parts):
            raise ValueError('unsafe projection path')
        key=name.casefold()
        if key in folded: raise ValueError('case-colliding projection paths')
        if len(entries) >= MAX_FILES or sum(map(len,entries.values())) + len(content) > MAX_BYTES:
            raise ValueError('projection exceeds limits')
        folded.add(key);entries[name]=content
    for rel, raw in checked_files(research, {'.md','.markdown','.txt'}):
        if rel.startswith('Second Brain Projection/') or rel == 'Second Brain Projection.md':
            raise ValueError('source conflicts with reserved projection paths')
        try:
            text=raw.decode('utf-8','strict')
        except UnicodeDecodeError:
            text=raw.decode('utf-8','replace'); counts['research_lossy'] += 1
        ext=Path(rel).suffix.lower()
        counts['research_text' if ext=='.txt' else 'research_markdown'] += 1
        add(rel, add_notice(text, str(PurePosixPath(mac_research)/rel)).encode('utf-8') if ext!='.txt' else raw)
    for rel, raw in checked_files(books, {'.md','.markdown'}):
        parent=str(PurePosixPath(rel).parent)
        category=COLLECTIONS.get(parent)
        if category is None: raise ValueError('unexpected book source directory')
        output_rel='Indexed Collections/'+rel
        target=wiki_target(output_rel)
        text=raw.decode('utf-8','strict')
        footer=f'\n\n---\nProjection collection: [[Second Brain Projection/{category}|{category}]]\n'
        add(output_rel,(add_notice(text,str(PurePosixPath(mac_books)/rel))+footer).encode('utf-8'))
        memberships[category].append(target); counts['book_notes'] += 1
        family=rel.split('/',1)[0]
        if parent.endswith('/books'):
            title=re.search(r'^#\s+(.+?)\s*$',text,re.MULTILINE)
            if title:
                book_titles.setdefault((family,normalize_title(title.group(1))),[]).append(target)
        else:
            titles=re.findall(r'^###\s+(.+?)\s+—\s+as\s+',text,re.MULTILINE)
            if titles: book_mentions.append((output_rel,family,titles))
    if not counts['research_markdown'] or not counts['book_notes']:
        raise ValueError('both source collections must contain notes')
    for output_rel,family,titles in book_mentions:
        matches=set()
        for title in titles:
            candidates=book_titles.get((family,normalize_title(title)),[])
            if len(candidates)==1: matches.add(candidates[0])
        if matches:
            explanation='\n### Books named in this source note\n\nThese links match the source note’s cited book names to unique book-summary titles; they do not independently verify the summaries.\n\n'
            explanation+=''.join(f'- [[{target}]]\n' for target in sorted(matches))
            entries[output_rel]+=explanation.encode('utf-8'); counts['matched_book_citations']+=len(matches)
    if sum(map(len,entries.values())) > MAX_BYTES: raise ValueError('projection exceeds limits')
    for category, paths in memberships.items():
        if not paths: raise ValueError('missing expected collection')
        lines=[f'# {category}', '', 'Folder membership from a dated private snapshot. These are source notes, not claims of conceptual relationships.', '']
        lines += [f'- [[{target}]]' for target in sorted(paths)]
        add(f'Second Brain Projection/{category}.md',('\n'.join(lines)+'\n').encode('utf-8'))
    hub=['# Second Brain Projection','',f'Private snapshot built from Orion-staged sources dated {observed_at}.',
         'This is a generated view: edits here do not update the authoritative notes.',
         'Research notes retain their original wikilinks. Collection links represent folder membership; additional book links match names explicitly cited by a source note.',
         'The book files are research summaries or technique notes, not the full books.',
         f"Research: {counts['research_markdown']} Markdown notes and {counts['research_text']} text files; {counts['research_lossy']} files required UTF-8 replacement.",
         f"Books and techniques: {counts['book_notes']} Markdown notes.", '', '## Research vault', '', '- [[Home]]', '','## Indexed collections','']
    hub += [f'- [[Second Brain Projection/{category}|{category}]]' for category in COLLECTIONS.values()]
    add('Second Brain Projection.md',('\n'.join(hub)+'\n').encode('utf-8'))
    manifest=hashlib.sha256()
    generated_at=int(datetime.datetime.now(datetime.timezone.utc).timestamp())
    created=False
    try:
        with output.open('xb') as f:
            created=True
            with tarfile.open(fileobj=f,mode='w') as archive:
                for name in sorted(entries):
                    data=entries[name]; info=tarfile.TarInfo(name);info.size=len(data);info.mode=0o600
                    info.mtime=generated_at
                    archive.addfile(info,io.BytesIO(data))
                    manifest.update(json.dumps([name,hashlib.sha256(data).hexdigest()],ensure_ascii=False,separators=(',',':')).encode()+b'\n')
    except BaseException:
        if created: output.unlink(missing_ok=True)
        raise
    return {'counts':counts,'generated_hubs':len(memberships)+1,'files':len(entries),'generated_at':datetime.datetime.fromtimestamp(generated_at,datetime.timezone.utc).isoformat(),'manifest_sha256':manifest.hexdigest(),'archive_sha256':hashlib.sha256(output.read_bytes()).hexdigest(),'coverage':'dated_private_projection_not_full_corpus','output':str(output)}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--research',type=Path,required=True);p.add_argument('--books',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--date',required=True);p.add_argument('--mac-research',required=True);p.add_argument('--mac-books',required=True)
    a=p.parse_args(); print(json.dumps(build(a.research,a.books,a.output,a.date,a.mac_research,a.mac_books)))
