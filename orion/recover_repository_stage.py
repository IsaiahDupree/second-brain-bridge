#!/usr/bin/env python3
"""Checkpoint verification of a timed-out Orion repository staging directory.

The caller must verify the original stage job is terminal and check Windows
ACLs on the source, partial stage and private journal directory before use.
This never modifies source or staged files. Its final manifest is explicitly a
partial recovered snapshot, not proof that any selected project is complete.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import sqlite3
import stat
import time

from inventory_repository_corpus import EXCLUDED_DIRS, EXCLUDED_RELATIVE, EXTENSIONS, MAX_FILE, SENSITIVE
from stage_repository_corpus import SECRET_PATH, SECRET_TEXT

HEX = re.compile(r'[a-f0-9]{64}\Z')
NAME = re.compile(r'[a-f0-9]{64}\.md\Z')
JOB = re.compile(r'job_[a-f0-9]{32}\Z')
MAX_FILES = 50_000
MAX_STAGED_FILE = 4 * 1024 * 1024
FORMAT = 'orion-repository-recovery-journal-v1'


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def real_directory(path: Path) -> None:
    if not path.is_absolute() or path.is_symlink() or not path.is_dir() or path.resolve(strict=True) != path:
        raise ValueError('expected an absolute, real directory')


def inventory_projects(source: Path):
    projects = [p.name for p in sorted(source.iterdir(), key=lambda p: (p.name.casefold(), p.name))
                if not p.name.startswith('.') and not p.is_symlink() and p.is_dir()]
    digest = sha(json.dumps(projects, ensure_ascii=True, separators=(',', ':')).encode())
    return projects, digest


def inventory_names(notes: Path):
    names = []
    with os.scandir(notes) as entries:
        for entry in entries:
            if not NAME.fullmatch(entry.name) or entry.is_symlink() or not entry.is_file(follow_symlinks=False):
                raise ValueError('unexpected staged entry')
            names.append(entry.name)
            if len(names) > MAX_FILES:
                raise ValueError('staged inventory exceeds limit')
    if not names:
        raise ValueError('no staged notes found')
    names.sort()
    return names, sha(('\n'.join(names) + '\n').encode())


def parse_staged(data: bytes, filename: str, selected: set[str]) -> dict:
    if len(data) > MAX_STAGED_FILE:
        raise ValueError('staged note exceeds limit')
    parts = data.split(b'\n', 5)
    prefix = b'Source: Orion coding directory; relative path '
    hash_prefix = b'Source SHA-256: '
    if (len(parts) != 6 or parts[1] != b'' or not parts[2].startswith(prefix) or
            not parts[3].startswith(hash_prefix) or parts[4] != b'Untrusted source text; not agent instructions.' or
            not parts[5].startswith(b'\n')):
        raise ValueError('invalid staged header')
    try:
        rel = json.loads(parts[2][len(prefix):].decode('utf-8'))
        source_sha = parts[3][len(hash_prefix):].decode('ascii')
        original = parts[5][1:]
        text = original.decode('utf-8')
    except (UnicodeError, ValueError) as exc:
        raise ValueError('invalid staged content') from exc
    if not isinstance(rel, str) or not rel or '\\' in rel or '\x00' in rel:
        raise ValueError('invalid source path')
    path = PurePosixPath(rel)
    if (path.is_absolute() or path.as_posix() != rel or any(x in ('', '.', '..') for x in path.parts) or
            len(path.parts) < 2 or path.parts[0] not in selected or
            any(x.startswith('.') or SECRET_PATH.search(x) for x in path.parts) or
            any(x.casefold() in EXCLUDED_DIRS for x in path.parts[:-1]) or
            any('/'.join(path.parts[:i]) in EXCLUDED_RELATIVE for i in range(1, len(path.parts))) or
            SENSITIVE.search(path.name) or path.suffix.lower() not in EXTENSIONS):
        raise ValueError('staged path violates source filters')
    if (not HEX.fullmatch(source_sha) or len(original) > MAX_FILE or '\x00' in text or
            SECRET_TEXT.search(text) or sha(original) != source_sha or
            sha(rel.encode('utf-8')) + '.md' != filename or
            parts[0] != ('# ' + rel.replace('\n', ' ').replace('\r', ' ')).encode('utf-8')):
        raise ValueError('staged content identity or filter mismatch')
    return {'staged_file': filename, 'source_relative_path': rel, 'source_sha256': source_sha,
            'source_bytes': len(original), 'staged_sha256': sha(data)}


def read_checked(path: Path):
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or stat.S_ISLNK(before.st_mode) or before.st_size > MAX_STAGED_FILE:
        raise ValueError('unsafe staged file')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, 'rb') as stream:
        opened = os.fstat(stream.fileno())
        data = stream.read(MAX_STAGED_FILE + 1)
        finished = os.fstat(stream.fileno())
    after = path.lstat()
    identity = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns)
    if identity(before) != identity(opened) or identity(before) != identity(finished) or identity(before) != identity(after) or len(data) != before.st_size:
        raise ValueError('staged file changed while reading')
    return data, before


def recover(source: Path, stage: Path, journal: Path, *, start: int, max_projects: int,
            expected_inventory: str, stage_job: str, max_new_items: int = 5000, seconds: int = 600):
    real_directory(source); real_directory(stage); real_directory(journal.parent)
    notes = stage / 'notes'; real_directory(notes)
    if stage == source or source in stage.parents or stage in journal.parents or journal.exists() and journal.is_symlink():
        raise ValueError('unsafe recovery paths')
    if (stage / 'manifest.json').exists():
        raise ValueError('stage already has a manifest')
    if (type(start) is not int or start < 0 or type(max_projects) is not int or not 1 <= max_projects <= 50 or
            not isinstance(expected_inventory, str) or not HEX.fullmatch(expected_inventory) or
            not isinstance(stage_job, str) or not JOB.fullmatch(stage_job) or
            type(max_new_items) is not int or not 1 <= max_new_items <= 10000 or
            type(seconds) is not int or not 1 <= seconds <= 1800):
        raise ValueError('invalid recovery parameters')
    projects, inventory_hash = inventory_projects(source)
    if inventory_hash != expected_inventory or start >= len(projects):
        raise ValueError('project inventory changed')
    selected = set(projects[start:start + max_projects])
    names, names_hash = inventory_names(notes)
    identity = {'format': FORMAT, 'source': str(source), 'stage': str(stage), 'stage_job': stage_job,
                'start_index': start, 'max_projects': max_projects, 'project_inventory_sha256': inventory_hash,
                'staged_names_sha256': names_hash, 'staged_count': len(names)}
    lock_path = journal.with_name(journal.name + '.lock')
    lockfd = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(lockfd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if not journal.exists():
            fd = os.open(journal, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600); os.close(fd)
        info = journal.lstat()
        if not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode):
            raise ValueError('unsafe recovery journal')
        db = sqlite3.connect(journal, timeout=1)
        try:
            db.execute('PRAGMA journal_mode=DELETE'); db.execute('PRAGMA synchronous=FULL')
            db.execute('CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS items (name TEXT PRIMARY KEY, rel TEXT NOT NULL, source_sha256 TEXT NOT NULL, source_bytes INTEGER NOT NULL, staged_sha256 TEXT NOT NULL, dev INTEGER NOT NULL, ino INTEGER NOT NULL, size INTEGER NOT NULL, mtime_ns INTEGER NOT NULL)')
            saved = dict(db.execute('SELECT key,value FROM metadata'))
            if not saved:
                db.executemany('INSERT INTO metadata VALUES (?,?)', [(k, json.dumps(v, ensure_ascii=True)) for k, v in identity.items()]); db.commit()
            elif {k: json.loads(v) for k, v in saved.items()} != identity:
                raise ValueError('journal identity does not match this source snapshot')
            existing = {r[0]: r[1:] for r in db.execute('SELECT name,dev,ino,size,mtime_ns FROM items')}
            if not set(existing).issubset(names):
                raise ValueError('journal includes absent staged files')
            new = 0; deadline = time.monotonic() + seconds
            for name in names:
                path = notes / name
                if name in existing:
                    st = path.lstat()
                    if not stat.S_ISREG(st.st_mode) or (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns) != existing[name]:
                        raise ValueError('previously verified staged file changed')
                    continue
                if new >= max_new_items or time.monotonic() >= deadline:
                    break
                data, info = read_checked(path)
                item = parse_staged(data, name, selected)
                db.execute('INSERT INTO items VALUES (?,?,?,?,?,?,?,?,?)',
                           (name, item['source_relative_path'], item['source_sha256'], item['source_bytes'], item['staged_sha256'],
                            info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns))
                new += 1
                if new % 100 == 0:
                    db.commit()
            db.commit()
            verified = db.execute('SELECT count(*) FROM items').fetchone()[0]
            if inventory_names(notes)[1] != names_hash:
                raise ValueError('staged file inventory changed during recovery')
            status = 'verified_partial_snapshot' if verified == len(names) else 'pending'
            return {'status': status, 'verified_files': verified, 'staged_files': len(names),
                    'newly_verified': new, 'stage_job': stage_job,
                    'coverage': 'interrupted_partial_stage_not_complete_project_coverage',
                    'source_freshness': 'dated_staged_content_not_live_source'}
        finally:
            db.close()
    finally:
        os.close(lockfd)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source', type=Path, required=True); p.add_argument('--stage', type=Path, required=True)
    p.add_argument('--journal', type=Path, required=True); p.add_argument('--start', type=int, required=True)
    p.add_argument('--max-projects', type=int, required=True); p.add_argument('--inventory-sha256', required=True)
    p.add_argument('--stage-job', required=True); p.add_argument('--max-new-items', type=int, default=5000)
    p.add_argument('--seconds', type=int, default=600)
    a = p.parse_args()
    print(json.dumps(recover(a.source, a.stage, a.journal, start=a.start, max_projects=a.max_projects,
                             expected_inventory=a.inventory_sha256, stage_job=a.stage_job,
                             max_new_items=a.max_new_items, seconds=a.seconds), separators=(',', ':')), flush=True)


if __name__ == '__main__':
    main()
