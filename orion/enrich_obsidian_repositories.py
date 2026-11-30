#!/usr/bin/env python3
"""Add source-checked Orion repository membership to a dated Obsidian vault.

All heavy work belongs on Orion. Inputs and output must live under directories
whose Windows ACL has been checked by the caller. The result is a new archive;
neither the original vault nor source repositories are modified. Links represent
only recorded folder membership, not semantic relationships.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import io
import json
import re
import sqlite3
import stat
import tarfile
import time
from collections import defaultdict
from pathlib import Path, PurePosixPath

from enrich_obsidian_conversations import clean, sha

HEX = re.compile(r'[a-f0-9]{64}\Z')
MAX_ENTRIES = 100_000
MAX_FILE = 4 * 1024 * 1024
MAX_TOTAL = 512 * 1024 * 1024
MAX_MANIFEST = 64 * 1024 * 1024
MAX_INDEX = 256 * 1024 * 1024
PREFIX = 'Second Brain Projection/Repository Snapshots'


def checked_file(path: Path, expected: str, limit: int) -> None:
    if not path.is_absolute() or not HEX.fullmatch(expected or ''):
        raise ValueError('absolute input path and SHA-256 are required')
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode) or
            getattr(info, 'st_file_attributes', 0) & 0x400 or info.st_size > limit or
            path.resolve(strict=True) != path):
        raise ValueError('input is not a bounded regular file')
    if sha(path) != expected:
        raise ValueError('input SHA-256 mismatch')


def valid_source_path(value: object) -> bool:
    if not isinstance(value, str) or not value or len(value) > 4096 or '\\' in value or '\x00' in value:
        return False
    p = PurePosixPath(value)
    return not p.is_absolute() and p.as_posix() == value and all(x not in ('', '.', '..') for x in p.parts)


def display(value: str) -> str:
    # Treat filenames as data, not Obsidian markup, HTML, or line breaks.
    encoded = json.dumps(value, ensure_ascii=True)[1:-1]
    return html.escape(encoded).replace('[', '&#91;').replace(']', '&#93;').replace('`', '&#96;')


def base_entries(path: Path) -> dict[str, bytes]:
    result, folded, total = {}, set(), 0
    with tarfile.open(path, 'r:*') as archive:
        for item in archive:
            name = item.name
            p = PurePosixPath(name)
            if (not item.isfile() or p.is_absolute() or '\\' in name or ':' in name or
                    any(x in ('', '.', '..') or x.startswith('.') for x in p.parts) or
                    item.size < 0 or item.size > MAX_FILE or name.casefold() in folded):
                raise ValueError('unsafe base archive member')
            source = archive.extractfile(item)
            data = source.read(item.size + 1) if source else b''
            if len(data) != item.size:
                raise ValueError('base archive member changed')
            total += len(data)
            if len(result) >= MAX_ENTRIES or total > MAX_TOTAL:
                raise ValueError('base archive exceeds limit')
            folded.add(name.casefold())
            result[name] = data
    if 'Second Brain Projection.md' not in result:
        raise ValueError('base projection hub is missing')
    return result


def batch_number(registration: dict) -> int:
    source = registration.get('source_id')
    if not isinstance(source, str) or not re.fullmatch(r'orion-repos-(?:0|[1-9][0-9]{0,5})', source):
        raise ValueError('invalid registered batch identity')
    batch = int(source.removeprefix('orion-repos-'))
    if batch > 100000 or registration.get('start_index', batch) != batch:
        raise ValueError('invalid registered batch identity')
    return batch


def checked_batch(root: Path, registration: dict):
    batch = batch_number(registration)
    index = root / f'repository-index-batch{batch}' / 'knowledge.sqlite'
    checked_file(index, registration.get('sha256'), MAX_INDEX)
    manifest_hash = registration.get('stage_manifest_sha256')
    if not isinstance(manifest_hash, str) or not HEX.fullmatch(manifest_hash):
        raise ValueError('invalid manifest pin')
    candidates = [root / f'repository-batch{batch}-{version}' / 'manifest.json' for version in ('e48fbc5b', '8e7a05f7', '85fa3d3b', 'recovered')]
    matches = [p for p in candidates if p.is_file() and not p.is_symlink() and p.stat().st_size <= MAX_MANIFEST and sha(p) == manifest_hash]
    if len(matches) != 1:
        raise ValueError('expected exactly one pinned stage manifest')
    checked_file(matches[0], manifest_hash, MAX_MANIFEST)
    manifest = json.loads(matches[0].read_text(encoding='utf-8'))
    normal = manifest.get('format') == 'orion-repository-stage-v1' and manifest.get('start_index') == batch
    recovered = (manifest.get('format') == 'orion-repository-recovered-shard-v1' and manifest.get('batch') == batch and
                 manifest.get('source_start_index') == registration.get('source_start_index') and
                 manifest.get('coverage') == 'recovered_partial_interrupted_repository_stage' and
                 registration.get('coverage') == 'recovered_partial_interrupted_repository_stage')
    if (not (normal or recovered) or manifest.get('project_inventory_sha256') != registration.get('source_project_inventory_sha256')):
        raise ValueError('stage manifest identity mismatch')
    files = manifest.get('files')
    if not isinstance(files, list) or len(files) != registration.get('note_count') or not 1 <= len(files) <= MAX_ENTRIES:
        raise ValueError('stage manifest count mismatch')
    staged = {}
    for item in files:
        if not isinstance(item, dict):
            raise ValueError('invalid manifest entry')
        name, rel = item.get('staged_file'), item.get('source_relative_path')
        original, digest = item.get('source_sha256'), item.get('staged_sha256')
        if (not isinstance(name, str) or not re.fullmatch(r'[a-f0-9]{64}\.md', name) or
                not valid_source_path(rel) or not HEX.fullmatch(original or '') or not HEX.fullmatch(digest or '') or
                hashlib.sha256(rel.encode('utf-8')).hexdigest() + '.md' != name or name in staged):
            raise ValueError('invalid staged source identity')
        staged[name] = (rel, original, digest)
    db = sqlite3.connect(index.as_uri() + '?mode=ro', uri=True)
    try:
        db.execute('PRAGMA query_only=ON')
        db.execute('PRAGMA trusted_schema=OFF')
        if db.execute('PRAGMA quick_check').fetchone() != ('ok',):
            raise ValueError('index integrity check failed')
        meta = dict(db.execute('SELECT key,value FROM metadata'))
        if (meta.get('source_id') != f'orion-repos-{batch}' or meta.get('format') != 'orion-fts-v1' or
                int(meta.get('note_count', '-1')) != len(files) or not meta.get('indexed_at')):
            raise ValueError('index metadata mismatch')
        seen = set()
        for name, digest in db.execute('SELECT rel,sha256 FROM notes ORDER BY rel'):
            if name in seen or name not in staged or staged[name][2] != digest:
                raise ValueError('manifest/index join failed')
            seen.add(name)
            rel, original, _ = staged[name]
            yield batch, name[:-3], rel, original, digest, meta['indexed_at'], recovered
        if len(seen) != len(staged):
            raise ValueError('manifest has unindexed files')
    finally:
        db.close()
    if sha(index) != registration['sha256'] or sha(matches[0]) != manifest_hash:
        raise ValueError('source changed during projection')


def build(base: Path, base_sha256: str, root: Path, registrations: list[dict], output: Path) -> dict:
    checked_file(base, base_sha256, MAX_TOTAL)
    if not root.is_absolute() or root.is_symlink() or not root.is_dir() or root.resolve(strict=True) != root:
        raise ValueError('repository snapshot root must be a real directory')
    if not output.is_absolute() or output.exists() or output.parent.is_symlink() or not output.parent.is_dir():
        raise ValueError('output must be new beneath a real directory')
    if not isinstance(registrations, list) or not 1 <= len(registrations) <= 50:
        raise ValueError('invalid registration list')
    ids = [batch_number(r) for r in registrations if isinstance(r, dict)]
    if len(ids) != len(registrations) or len(set(ids)) != len(ids):
        raise ValueError('duplicate or invalid registration')
    if len({r.get('source_project_inventory_sha256') for r in registrations}) != 1:
        raise ValueError('repository inventory snapshots differ')
    entries = base_entries(base)
    if sha(base) != base_sha256:
        raise ValueError('base archive changed during projection')
    if any(x.startswith(PREFIX + '/') for x in entries):
        raise ValueError('repository graph namespace already exists')
    folded = {x.casefold() for x in entries}
    total = sum(map(len, entries.values()))
    def add(name: str, text: str):
        nonlocal total
        data = text.encode('utf-8')
        if name.casefold() in folded or len(data) > MAX_FILE or len(entries) >= MAX_ENTRIES or total + len(data) > MAX_TOTAL:
            raise ValueError('projection output collision or limit')
        folded.add(name.casefold()); entries[name] = data; total += len(data)
    groups, seen_sources = defaultdict(list), set()
    counts = {'repository_file_nodes': 0, 'repository_hubs': 0, 'batches': len(registrations)}
    for registration in sorted(registrations, key=batch_number):
        for batch, identifier, rel, original, staged, indexed_at, recovered in checked_batch(root, registration):
            folded_rel = rel.casefold()
            if folded_rel in seen_sources:
                raise ValueError('duplicate source path across batches')
            seen_sources.add(folded_rel)
            repo = rel.split('/', 1)[0] if '/' in rel else '(root files)'
            hub = f'{PREFIX}/Projects/Repository {clean(repo, 45)} {hashlib.sha256(repo.encode()).hexdigest()[:16]}'
            node = f'{PREFIX}/Files/{clean(PurePosixPath(rel).name, 55)} {identifier[:24]}'
            url = f'http://127.0.0.1:8842/api/orion-repository-note?id={identifier}&batch={batch}'
            coverage = 'recovered partial interrupted' if recovered else 'filtered'
            body = (f'# {display(PurePosixPath(rel).name)}\n\n'
                    f'Dated, {coverage} Orion repository snapshot indexed {display(indexed_at)}. '
                    'Folder membership is recorded evidence, not a semantic claim.\n\n'
                    f'- Source path: <code>{display(rel)}</code>\n'
                    f'- Original source SHA-256: `{original}`\n- Indexed snapshot SHA-256: `{staged}`\n'
                    f'- [Read the indexed snapshot]({url})\n- [[{hub}|Repository folder]]\n')
            add(node + '.md', body)
            groups[(repo, hub)].append(node)
            counts['repository_file_nodes'] += 1
    for (repo, hub), nodes in sorted(groups.items()):
        body = (f'# Repository folder {display(repo)}\n\n'
                'Membership from dated, filtered Orion source snapshots; excluded files and other sources are not represented.\n\n'
                f'[[{PREFIX}/Repository Snapshots|Repository Snapshots]]\n\n' +
                ''.join(f'- [[{node}]]\n' for node in sorted(nodes)))
        add(hub + '.md', body)
        counts['repository_hubs'] += 1
    hub_body = ('# Repository Snapshots\n\nDated filtered source snapshots; paths group files by recorded top-level folder. '
                'No semantic relationships or complete repository coverage are claimed.\n\n'
                '[[Second Brain Projection]]\n\n' +
                ''.join(f'- [[{hub}|{clean(repo, 70)}]]\n' for repo, hub in sorted(groups)))
    add(PREFIX + '/Repository Snapshots.md', hub_body)
    entries['Second Brain Projection.md'] += f'\n## Repository snapshots\n\n- [[{PREFIX}/Repository Snapshots|Repository Snapshots]]\n'.encode()
    digest = hashlib.sha256()
    created = False
    try:
        with output.open('xb') as f:
            created = True
            with tarfile.open(fileobj=f, mode='w:gz') as archive:
                for name, data in sorted(entries.items()):
                    info = tarfile.TarInfo(name); info.size = len(data); info.mode = 0o600; info.mtime = int(time.time())
                    archive.addfile(info, io.BytesIO(data))
                    digest.update(json.dumps([name, hashlib.sha256(data).hexdigest()], ensure_ascii=False, separators=(',', ':')).encode() + b'\n')
    except BaseException:
        if created:
            output.unlink(missing_ok=True)
        raise
    return {'counts': counts, 'files': len(entries), 'manifest_sha256': digest.hexdigest(),
            'archive_sha256': sha(output), 'coverage': 'filtered_repository_membership_not_full_corpus', 'output': str(output)}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', type=Path, required=True); parser.add_argument('--base-sha256', required=True)
    parser.add_argument('--root', type=Path, required=True); parser.add_argument('--registrations', type=Path, required=True)
    parser.add_argument('--registrations-sha256', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    checked_file(args.registrations, args.registrations_sha256, 1024 * 1024)
    print(json.dumps(build(args.base, args.base_sha256, args.root, json.loads(args.registrations.read_text()), args.output)), flush=True)
