#!/usr/bin/env python3
"""Read a bounded FTS result from a verified private Orion index job.

The command-line entry accepts one JSON request on stdin and never accepts a
filesystem path. Callers select a completed, pinned worker job; indexed text is
untrusted reference material. No writes or index builds occur here.
"""
import hashlib
import json
import re
import sqlite3
import stat
import sys
from pathlib import Path, PurePosixPath

JOB = re.compile(r'wrk_[a-f0-9]{32}\Z')
HEX = re.compile(r'[a-f0-9]{64}\Z')
TERM = re.compile(r'[a-z0-9]{3,100}\Z')
SOURCES = {'obsidian-full'}
MAX_DB = 256 * 1024 * 1024


def real_regular(path: Path) -> None:
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400 or not stat.S_ISREG(info.st_mode) or path.resolve(strict=True) != path:
        raise ValueError('unsafe job file')


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def search(root: Path, request: dict) -> dict:
    if not isinstance(request, dict) or set(request) != {'job_id', 'source_id', 'sha256', 'terms', 'limit'}:
        raise ValueError('invalid request fields')
    job, source, sha, terms, limit = (request[k] for k in ('job_id', 'source_id', 'sha256', 'terms', 'limit'))
    if not isinstance(job, str) or not JOB.fullmatch(job) or source not in SOURCES or not isinstance(sha, str) or not HEX.fullmatch(sha):
        raise ValueError('invalid source identity')
    if not isinstance(terms, list) or not 1 <= len(terms) <= 8 or any(not isinstance(x, str) or not TERM.fullmatch(x) for x in terms) or type(limit) is not int or not 1 <= limit <= 20:
        raise ValueError('invalid search bounds')
    if not root.is_absolute() or root.resolve(strict=True) != root or not root.is_dir():
        raise ValueError('unsafe jobs root')
    directory = root / job
    if directory.is_symlink() or directory.resolve(strict=True) != directory or not directory.is_dir():
        raise ValueError('unsafe job directory')
    record = directory / 'job.json'; real_regular(record)
    if record.stat().st_size > 1024 * 1024:
        raise ValueError('job record too large')
    data = json.loads(record.read_text(encoding='utf-8'))
    if data.get('job_id') != job or data.get('status') != 'succeeded' or data.get('job_type') != 'knowledge.vault_index' or data.get('params', {}).get('vault_id') != source:
        raise ValueError('job identity mismatch')
    files = [x for x in data.get('artifacts', []) if x.get('name') == 'knowledge.sqlite']
    if len(files) != 1 or files[0].get('sha256') != sha or type(files[0].get('bytes')) is not int or not 0 < files[0]['bytes'] <= MAX_DB:
        raise ValueError('artifact manifest mismatch')
    path = directory / 'out' / 'knowledge.sqlite'; real_regular(path)
    if path.stat().st_size != files[0]['bytes'] or digest(path) != sha:
        raise ValueError('artifact hash mismatch')
    db = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)
    try:
        meta = dict(db.execute('SELECT key,value FROM metadata'))
        if meta.get('format') != 'orion-fts-v1' or meta.get('source_id') != source or not meta.get('indexed_at') or not HEX.fullmatch(meta.get('manifest_sha256', '')):
            raise ValueError('index metadata mismatch')
        expression = ' OR '.join('"' + t + '"' for t in terms)
        rows = db.execute('''SELECT notes.rel,notes.title,notes.sha256,
            snippet(notes_fts,1,'','',' … ',40)
            FROM notes_fts JOIN notes ON notes.rowid=notes_fts.rowid
            WHERE notes_fts MATCH ? ORDER BY bm25(notes_fts,3.0,1.0),notes.mtime DESC LIMIT ?''', (expression, limit)).fetchall()
        results = []
        for rel, title, note_hash, snippet in rows:
            p = PurePosixPath(rel)
            if not isinstance(rel, str) or p.is_absolute() or p.as_posix() != rel or '\\' in rel or any(x in ('', '.', '..') for x in p.parts) or not HEX.fullmatch(note_hash):
                raise ValueError('unsafe indexed note')
            results.append({'relative_path': rel, 'title': title[:300], 'snippet': snippet[:4000], 'sha256': note_hash})
        return {'source_id': source, 'job_id': job, 'artifact_sha256': sha, 'indexed_at': meta['indexed_at'],
                'note_count': int(meta['note_count']), 'manifest_sha256': meta['manifest_sha256'], 'results': results,
                'coverage': 'dated_partial_obsidian_projection', 'evidence': 'orion_private_index_query'}
    finally:
        db.close()


def main():
    raw = sys.stdin.buffer.read(16385)
    if len(raw) > 16384:
        raise ValueError('request too large')
    request = json.loads(raw.decode('utf-8'))
    root = Path('C:/Users/Isaia/AppData/Local/SecondBrainOrion/private/jobs')
    print(json.dumps(search(root, request), ensure_ascii=True, separators=(',', ':')))


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print(json.dumps({'error': type(error).__name__}), file=sys.stderr)
        sys.exit(1)
