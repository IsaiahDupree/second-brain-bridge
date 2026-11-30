#!/usr/bin/env python3
"""Plan bounded index shards from a fully verified, interrupted stage journal.

The plan contains only staged-file identifiers and aggregate sizes; paths and
source content remain in the private journal. Its records are still a partial
snapshot of an interrupted source scan. Run bulk planning on Orion after the
caller verifies the journal's Windows ACL and source job provenance.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import stat

HEX = re.compile(r'[a-f0-9]{64}\Z')
NAME = re.compile(r'[a-f0-9]{64}\.md\Z')
JOB = re.compile(r'job_[a-f0-9]{32}\Z')
MAX_JOURNAL = 128 * 1024 * 1024
MAX_SHARD_BYTES = 24 * 1024 * 1024
MAX_SHARD_ITEMS = 5000
MAX_SHARDS = 40


def file_sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def plan(journal: Path, expected_sha: str, output: Path, *, stage_job: str,
         expected_inventory: str, batch_base: int, max_shard_items: int = MAX_SHARD_ITEMS,
         max_shard_bytes: int = MAX_SHARD_BYTES) -> dict:
    if (not journal.is_absolute() or not output.is_absolute() or not HEX.fullmatch(expected_sha or '') or
            not HEX.fullmatch(expected_inventory or '') or not JOB.fullmatch(stage_job or '') or
            type(batch_base) is not int or not 0 <= batch_base <= 100000 - MAX_SHARDS or
            type(max_shard_items) is not int or not 1 <= max_shard_items <= MAX_SHARD_ITEMS or
            type(max_shard_bytes) is not int or not 1 <= max_shard_bytes <= MAX_SHARD_BYTES):
        raise ValueError('invalid plan parameters')
    info = journal.lstat()
    if (not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode) or
            getattr(info, 'st_file_attributes', 0) & 0x400 or info.st_size > MAX_JOURNAL or
            journal.resolve(strict=True) != journal or file_sha(journal) != expected_sha):
        raise ValueError('unsafe or changed journal')
    if output.exists() or output.is_symlink() or output.parent.is_symlink() or not output.parent.is_dir():
        raise ValueError('output must be a new file in a real directory')
    db = sqlite3.connect(journal.as_uri() + '?mode=ro', uri=True)
    try:
        db.execute('PRAGMA query_only=ON'); db.execute('PRAGMA trusted_schema=OFF')
        if db.execute('PRAGMA quick_check').fetchone() != ('ok',):
            raise ValueError('recovery journal integrity failed')
        meta = {k: json.loads(v) for k, v in db.execute('SELECT key,value FROM metadata')}
        if (meta.get('format') != 'orion-repository-recovery-journal-v1' or meta.get('stage_job') != stage_job or
                meta.get('project_inventory_sha256') != expected_inventory or
                type(meta.get('staged_count')) is not int or not 1 <= meta['staged_count'] <= 50000):
            raise ValueError('journal identity mismatch')
        count = db.execute('SELECT count(*) FROM items').fetchone()[0]
        if count != meta['staged_count']:
            raise ValueError('journal has unverified staged files')
        shards, current, seen = [], [], set()
        total_bytes = 0
        def finish():
            if current:
                shards.append({'batch': batch_base + len(shards), 'first': current[0][0], 'last': current[-1][0],
                               'files': len(current), 'staged_bytes': sum(x[1] for x in current)})
                current.clear()
        current_bytes = 0
        for name, staged_size, staged_sha in db.execute('SELECT name,size,staged_sha256 FROM items ORDER BY name'):
            if (not isinstance(name, str) or not NAME.fullmatch(name) or name in seen or
                    type(staged_size) is not int or not 1 <= staged_size <= 4 * 1024 * 1024 or
                    not isinstance(staged_sha, str) or not HEX.fullmatch(staged_sha)):
                raise ValueError('invalid recovered journal item')
            seen.add(name)
            if staged_size > max_shard_bytes:
                raise ValueError('staged file exceeds shard size limit')
            if current and (len(current) >= max_shard_items or current_bytes + staged_size > max_shard_bytes):
                finish(); current_bytes = 0
            current.append((name, staged_size)); current_bytes += staged_size; total_bytes += staged_size
        finish()
        if len(seen) != count or not 1 <= len(shards) <= MAX_SHARDS:
            raise ValueError('recovered snapshot exceeds shard limit')
    finally:
        db.close()
    if file_sha(journal) != expected_sha:
        raise ValueError('journal changed while planning')
    result = {'format': 'orion-repository-recovery-shard-plan-v1', 'journal_sha256': expected_sha,
              'stage_job': stage_job, 'source_project_inventory_sha256': expected_inventory,
              'source_start_index': meta['start_index'], 'staged_names_sha256': meta['staged_names_sha256'],
              'files': count, 'staged_bytes': total_bytes,
              'coverage': 'interrupted_partial_stage_not_complete_project_coverage', 'shards': shards}
    created = False
    try:
        with output.open('x', encoding='utf-8') as f:
            created = True
            json.dump(result, f, ensure_ascii=True, separators=(',', ':'))
    except BaseException:
        if created:
            output.unlink(missing_ok=True)
        raise
    return {'files': count, 'shards': len(shards), 'staged_bytes': total_bytes,
            'plan_sha256': file_sha(output), 'coverage': result['coverage']}


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--journal', type=Path, required=True); p.add_argument('--journal-sha256', required=True)
    p.add_argument('--output', type=Path, required=True); p.add_argument('--stage-job', required=True)
    p.add_argument('--inventory-sha256', required=True); p.add_argument('--batch-base', type=int, required=True)
    a = p.parse_args()
    print(json.dumps(plan(a.journal, a.journal_sha256, a.output, stage_job=a.stage_job,
                          expected_inventory=a.inventory_sha256, batch_base=a.batch_base), separators=(',', ':')), flush=True)
