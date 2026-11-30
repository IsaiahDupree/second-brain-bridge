#!/usr/bin/env python3
"""Build one bounded FTS index from a verified partial-recovery shard plan.

The caller must verify Orion ACLs and the original failed-stage/job provenance.
Output is new, private staging data and is not registered by this script.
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

from plan_recovered_repository_shards import HEX, NAME, file_sha
from recover_repository_stage import read_checked

MAX_INPUT = 24 * 1024 * 1024
MAX_ITEMS = 5000
MAX_DB = 256 * 1024 * 1024


def pinned(path: Path, expected: str, limit: int):
    if not path.is_absolute() or not isinstance(expected, str) or not HEX.fullmatch(expected):
        raise ValueError('invalid input pin')
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode) or
            getattr(info, 'st_file_attributes', 0) & 0x400 or info.st_size > limit or
            path.resolve(strict=True) != path or file_sha(path) != expected):
        raise ValueError('unsafe or changed input')


def build(journal: Path, journal_sha: str, plan_path: Path, plan_sha: str, stage: Path, root: Path, batch: int) -> dict:
    pinned(journal, journal_sha, 128 * 1024 * 1024)
    pinned(plan_path, plan_sha, 1024 * 1024)
    if type(batch) is not int or not 0 <= batch <= 100000:
        raise ValueError('invalid batch')
    for path in (stage, root, stage / 'notes'):
        if not path.is_absolute() or path.is_symlink() or not path.is_dir() or path.resolve(strict=True) != path:
            raise ValueError('unsafe source or output directory')
    plan = json.loads(plan_path.read_text(encoding='utf-8'))
    if (plan.get('format') != 'orion-repository-recovery-shard-plan-v1' or plan.get('journal_sha256') != journal_sha or
            plan.get('coverage') != 'interrupted_partial_stage_not_complete_project_coverage' or
            not HEX.fullmatch(plan.get('source_project_inventory_sha256', '')) or
            not isinstance(plan.get('shards'), list) or len(plan['shards']) > 40):
        raise ValueError('invalid recovery plan')
    matches = [s for s in plan['shards'] if isinstance(s, dict) and s.get('batch') == batch]
    if len(matches) != 1:
        raise ValueError('batch not unique in recovery plan')
    selected = matches[0]
    first, last = selected.get('first'), selected.get('last')
    if (not isinstance(first, str) or not isinstance(last, str) or not NAME.fullmatch(first) or
            not NAME.fullmatch(last) or first > last or type(selected.get('files')) is not int or
            not 1 <= selected['files'] <= MAX_ITEMS or type(selected.get('staged_bytes')) is not int or
            not 1 <= selected['staged_bytes'] <= MAX_INPUT):
        raise ValueError('invalid shard bounds')
    source = sqlite3.connect(journal.as_uri() + '?mode=ro', uri=True)
    try:
        source.execute('PRAGMA query_only=ON'); source.execute('PRAGMA trusted_schema=OFF')
        if source.execute('PRAGMA quick_check').fetchone() != ('ok',):
            raise ValueError('recovery journal integrity failed')
        meta = {k: json.loads(v) for k, v in source.execute('SELECT key,value FROM metadata')}
        count = source.execute('SELECT count(*) FROM items').fetchone()[0]
        if (meta.get('format') != 'orion-repository-recovery-journal-v1' or meta.get('stage') != str(stage) or
                meta.get('stage_job') != plan.get('stage_job') or meta.get('staged_count') != count or
                meta.get('project_inventory_sha256') != plan['source_project_inventory_sha256'] or
                meta.get('staged_names_sha256') != plan.get('staged_names_sha256')):
            raise ValueError('recovery journal identity mismatch')
        rows = source.execute('SELECT name,rel,source_sha256,source_bytes,staged_sha256,dev,ino,size,mtime_ns '
                              'FROM items WHERE name>=? AND name<=? ORDER BY name', (first, last)).fetchall()
        if (len(rows) != selected['files'] or not rows or rows[0][0] != first or rows[-1][0] != last or
                sum(row[7] for row in rows) != selected['staged_bytes']):
            raise ValueError('recovery shard differs from plan')
        index_dir = root / f'repository-index-batch{batch}'
        manifest_dir = root / f'repository-batch{batch}-recovered'
        if index_dir.exists() or index_dir.is_symlink() or manifest_dir.exists() or manifest_dir.is_symlink():
            raise ValueError('shard output already exists')
        index_dir.mkdir(mode=0o700)
        try:
            manifest_dir.mkdir(mode=0o700)
        except BaseException:
            index_dir.rmdir()
            raise
        index = index_dir / 'knowledge.sqlite'
        output = sqlite3.connect(index)
        entries = []
        staged_manifest = hashlib.sha256()
        try:
            output.executescript('''PRAGMA journal_mode=DELETE; PRAGMA secure_delete=ON;
                CREATE TABLE notes (rel TEXT PRIMARY KEY, title TEXT NOT NULL, text TEXT NOT NULL,
                                    mtime REAL NOT NULL, size INTEGER NOT NULL, sha256 TEXT NOT NULL,
                                    encoding TEXT NOT NULL, replacement_count INTEGER NOT NULL);
                CREATE VIRTUAL TABLE notes_fts USING fts5(title, text, content=notes, content_rowid=rowid);
                CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);''')
            for name, rel, source_sha, source_bytes, staged_sha, dev, ino, size, mtime_ns in rows:
                if not NAME.fullmatch(name) or not HEX.fullmatch(source_sha) or not HEX.fullmatch(staged_sha):
                    raise ValueError('invalid journal item')
                data, info = read_checked(stage / 'notes' / name)
                if ((info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns) != (dev, ino, size, mtime_ns) or
                        hashlib.sha256(data).hexdigest() != staged_sha):
                    raise ValueError('staged file changed after recovery')
                text = data.decode('utf-8', 'strict')
                title = next((line[2:].strip() for line in text.splitlines() if line.startswith('# ')), name[:-3])
                output.execute('INSERT INTO notes VALUES (?,?,?,?,?,?,?,?)',
                               (name, title, text, info.st_mtime * 1000, len(data), staged_sha, 'utf8', 0))
                staged_manifest.update(json.dumps([name, staged_sha], ensure_ascii=False, separators=(',', ':')).encode() + b'\n')
                entries.append({'staged_file': name, 'source_relative_path': rel, 'source_sha256': source_sha,
                                'source_bytes': source_bytes, 'staged_sha256': staged_sha})
            output.execute("INSERT INTO notes_fts(notes_fts) VALUES ('rebuild')")
            indexed_at = dt.datetime.now(dt.timezone.utc).isoformat().replace('+00:00', 'Z')
            values = {'source_id': f'orion-repos-{batch}', 'indexed_at': indexed_at, 'note_count': str(len(rows)),
                      'manifest_sha256': staged_manifest.hexdigest(), 'ignored_symlinks': '0', 'lossy_notes': '0',
                      'replacement_count': '0', 'format': 'orion-fts-v1',
                      'coverage': 'recovered_partial_interrupted_repository_stage'}
            output.executemany('INSERT INTO metadata VALUES (?,?)', values.items()); output.commit()
            if output.execute('PRAGMA integrity_check').fetchone() != ('ok',):
                raise ValueError('index integrity failed')
        finally:
            output.close()
        if index.stat().st_size > MAX_DB:
            raise ValueError('index exceeds query size limit')
        with index.open('r+b') as f:
            os.fsync(f.fileno())
        manifest = {'format': 'orion-repository-recovered-shard-v1', 'batch': batch,
                    'source_start_index': plan['source_start_index'], 'stage_job': plan['stage_job'],
                    'project_inventory_sha256': plan['source_project_inventory_sha256'],
                    'plan_sha256': plan_sha, 'journal_sha256': journal_sha,
                    'coverage': 'recovered_partial_interrupted_repository_stage', 'files': entries}
        manifest_path = manifest_dir / 'manifest.json'
        with manifest_path.open('x', encoding='utf-8') as f:
            json.dump(manifest, f, ensure_ascii=True, separators=(',', ':')); f.flush(); os.fsync(f.fileno())
        if file_sha(journal) != journal_sha or file_sha(plan_path) != plan_sha:
            raise ValueError('recovery inputs changed during indexing')
        return {'batch': batch, 'note_count': len(rows), 'index_sha256': file_sha(index),
                'manifest_sha256': file_sha(manifest_path), 'indexed_at': indexed_at,
                'index_bytes': index.stat().st_size, 'plan_sha256': plan_sha, 'journal_sha256': journal_sha,
                'coverage': manifest['coverage']}
    finally:
        source.close()


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--journal', type=Path, required=True); p.add_argument('--journal-sha256', required=True)
    p.add_argument('--plan', type=Path, required=True); p.add_argument('--plan-sha256', required=True)
    p.add_argument('--stage', type=Path, required=True); p.add_argument('--root', type=Path, required=True)
    p.add_argument('--batch', type=int, required=True)
    a = p.parse_args()
    print(json.dumps(build(a.journal, a.journal_sha256, a.plan, a.plan_sha256, a.stage, a.root, a.batch), separators=(',', ':')), flush=True)
