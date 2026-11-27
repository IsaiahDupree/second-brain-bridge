#!/usr/bin/env python3
"""Build a private, complete SQLite/FTS snapshot on Orion from a staged vault.

This is a compute component, not an API or a registered Orion job. Run bulk
indexing only through an authenticated, scoped Orion worker once registered.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat
import tempfile

MAX_FILE = 4 * 1024 * 1024
MAX_NOTES = 100_000
EXTENSIONS = {'.md', '.markdown', '.txt'}


def is_link(path: Path) -> bool:
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, 'st_file_attributes', 0) & 0x400)


def inventory(root: Path) -> tuple[list[tuple[str, int, int]], int]:
    """Inventory twice around indexing; inaccessible entries fail the build."""
    rows: list[tuple[str, int, int]] = []
    ignored_links = 0
    def fail(error: OSError) -> None:
        raise error
    for directory, dirs, files in os.walk(root, topdown=True, followlinks=False, onerror=fail):
        base = Path(directory)
        kept = []
        for name in sorted(dirs):
            if name.startswith('.'):
                continue
            if is_link(base / name):
                ignored_links += 1
            else:
                kept.append(name)
        dirs[:] = kept
        for name in sorted(files):
            path = base / name
            if name.startswith('.') or path.suffix.lower() not in EXTENSIONS:
                continue
            if is_link(path):
                ignored_links += 1
                continue
            info = path.stat()
            if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_FILE:
                raise ValueError(f'unsupported note or note exceeds limit: {path.relative_to(root)}')
            rows.append((path.relative_to(root).as_posix(), info.st_size, info.st_mtime_ns))
            if len(rows) > MAX_NOTES:
                raise ValueError('vault exceeds note limit')
    return rows, ignored_links


def build(source: Path, output: Path, source_id: str, *, replace_invalid_utf8: bool = False) -> dict:
    root = source.resolve(strict=True)
    if not root.is_dir() or not source_id.strip() or len(source_id) > 100:
        raise ValueError('source must be a directory and source_id must be 1–100 characters')
    parent = output.parent.resolve(strict=True)
    target = parent / output.name
    if target == root or root in target.parents:
        raise ValueError('output must be outside the source vault')
    if target.is_symlink():
        raise ValueError('output cannot be a symlink')
    fd, tmp_name = tempfile.mkstemp(prefix='.brain-index-', suffix='.sqlite', dir=parent)
    if hasattr(os, 'fchmod'):
        os.fchmod(fd, 0o600)
    os.close(fd)
    tmp = Path(tmp_name)
    count, ignored_links, lossy_notes, replacement_count = 0, 0, 0, 0
    manifest = hashlib.sha256()
    try:
        db = sqlite3.connect(tmp)
        try:
            db.executescript('''PRAGMA journal_mode=DELETE; PRAGMA secure_delete=ON;
                CREATE TABLE notes (rel TEXT PRIMARY KEY, title TEXT NOT NULL, text TEXT NOT NULL,
                                    mtime REAL NOT NULL, size INTEGER NOT NULL, sha256 TEXT NOT NULL,
                                    encoding TEXT NOT NULL, replacement_count INTEGER NOT NULL);
                CREATE VIRTUAL TABLE notes_fts USING fts5(title, text, content=notes, content_rowid=rowid);
                CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);''')
            initial, ignored_links = inventory(root)
            for rel, expected_size, expected_mtime_ns in initial:
                path = root / rel
                if is_link(path):
                    raise RuntimeError(f'note became a link while indexing: {rel}')
                data = path.read_bytes()
                after = path.stat()
                if (expected_mtime_ns, expected_size) != (after.st_mtime_ns, after.st_size) or len(data) != expected_size:
                    raise RuntimeError(f'note changed while indexing: {rel}')
                encoding = 'utf8'
                replacements = 0
                try:
                    text = data.decode('utf-8')
                except UnicodeDecodeError:
                    if not replace_invalid_utf8:
                        raise
                    text = data.decode('utf-8', errors='replace')
                    replacements = text.count('\ufffd')
                    encoding = 'utf8_replacement'
                    lossy_notes += 1
                    replacement_count += replacements
                title = next((line[2:].strip() for line in text.splitlines() if line.startswith('# ')), path.stem)
                digest = hashlib.sha256(data).hexdigest()
                db.execute('INSERT INTO notes VALUES (?,?,?,?,?,?,?,?)', (rel, title, text, after.st_mtime * 1000, len(data), digest, encoding, replacements))
                manifest.update(json.dumps([rel, digest], ensure_ascii=False, separators=(',', ':')).encode() + b'\n')
                count += 1
            if inventory(root) != (initial, ignored_links):
                raise RuntimeError('vault inventory changed during indexing')
            if count == 0:
                raise ValueError('source contains no indexable notes; refusing to replace an existing snapshot')
            db.execute("INSERT INTO notes_fts(notes_fts) VALUES ('rebuild')")
            indexed_at = dt.datetime.now(dt.timezone.utc).isoformat().replace('+00:00', 'Z')
            values = {'source_id': source_id, 'indexed_at': indexed_at, 'note_count': str(count),
                      'manifest_sha256': manifest.hexdigest(), 'ignored_symlinks': str(ignored_links), 'lossy_notes': str(lossy_notes),
                      'replacement_count': str(replacement_count), 'format': 'orion-fts-v1'}
            db.executemany('INSERT INTO metadata VALUES (?,?)', values.items())
            db.commit()
            if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise RuntimeError('SQLite integrity check failed')
        finally:
            db.close()
        # Windows FlushFileBuffers requires a handle opened for writing.
        with tmp.open('r+b') as file:
            os.fsync(file.fileno())
        os.replace(tmp, target)
        return {**values, 'output': str(target)}
    finally:
        if tmp.exists():
            tmp.unlink()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--source-id', required=True)
    parser.add_argument('--replace-invalid-utf8', action='store_true', help='Index malformed UTF-8 with replacement characters and label affected notes')
    args = parser.parse_args()
    print(json.dumps(build(args.source, args.output, args.source_id, replace_invalid_utf8=args.replace_invalid_utf8)))
