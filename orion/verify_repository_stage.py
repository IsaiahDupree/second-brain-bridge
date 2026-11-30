#!/usr/bin/env python3
"""Independently verify a staged repository batch against its current sources.

Run bulk checks on Orion. This checks byte identity and membership, not secret
removal, live-source atomicity, Windows ACLs, or completeness of excluded files.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat

HEX = re.compile(r'[a-f0-9]{64}\Z')
MAX_FILES = 50000
MAX_FILE = 4 * 1024 * 1024
MAX_MANIFEST = 64 * 1024 * 1024


def read_checked(root: Path, relative: str, limit: int) -> bytes:
    path = root.joinpath(*PurePosixPath(relative).parts)
    if path.resolve(strict=True) != path or root not in path.parents:
        raise ValueError('source path traverses a link or leaves its root')
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or getattr(before, 'st_file_attributes', 0) & 0x400:
        raise ValueError('source is not a regular non-reparse file')
    if before.st_size > limit or not hasattr(os, 'O_NOFOLLOW'):
        raise ValueError('source too large or no-follow unavailable')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, 'rb') as f:
        opened = os.fstat(f.fileno())
        raw = f.read(limit + 1)
        finished = os.fstat(f.fileno())
    after = path.lstat()
    identity = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns)
    if any(identity(s) != identity(before) for s in (opened, finished, after)) or len(raw) != before.st_size:
        raise ValueError('source changed while being verified')
    return raw


def verify(source: Path, staged: Path, manifest_sha256: str) -> dict:
    if not HEX.fullmatch(manifest_sha256 or ''):
        raise ValueError('manifest SHA-256 pin is required')
    for root in (source, staged):
        if not root.is_absolute() or root.is_symlink() or not root.is_dir() or root.resolve(strict=True) != root:
            raise ValueError('roots must be real absolute directories')
    if source == staged or source in staged.parents or staged in source.parents:
        raise ValueError('source and staged roots must be separate')
    raw = read_checked(staged, 'manifest.json', MAX_MANIFEST)
    if hashlib.sha256(raw).hexdigest() != manifest_sha256:
        raise ValueError('manifest hash mismatch')
    data = json.loads(raw)
    rows = data.get('files')
    if data.get('format') != 'orion-repository-stage-v1' or data.get('source') != 'orion-coding-directory' or not isinstance(rows, list) or not 0 < len(rows) <= MAX_FILES:
        raise ValueError('invalid stage identity or count')
    if data.get('counts', {}).get('included_files') != len(rows):
        raise ValueError('stage count mismatch')
    projects = [p for p in sorted(source.iterdir(), key=lambda p: (p.name.casefold(), p.name)) if not p.name.startswith('.') and not p.is_symlink() and p.is_dir()]
    inventory = hashlib.sha256(json.dumps([p.name for p in projects], ensure_ascii=True, separators=(',', ':')).encode()).hexdigest()
    start, total, next_index = data.get('start_index'), data.get('total_projects'), data.get('next_index')
    if inventory != data.get('project_inventory_sha256') or total != len(projects) or type(start) is not int or start < 0 or start > total:
        raise ValueError('project inventory changed')
    end = total if next_index is None else next_index
    if type(end) is not int or not (start < end <= total or start == end == total == 0 and next_index is None):
        raise ValueError('invalid batch bounds')
    selected = {p.name for p in projects[start:end]}
    names, paths = set(), set()
    for row in rows:
        if not isinstance(row, dict): raise ValueError('invalid manifest row')
        rel, name = row.get('source_relative_path'), row.get('staged_file')
        if not isinstance(rel, str) or not rel or '\\' in rel or rel.startswith('/') or any(p in ('', '.', '..') for p in rel.split('/')):
            raise ValueError('invalid source path')
        if (len(rel.split('/')) > 1 and rel.split('/')[0] not in selected) or (len(rel.split('/')) == 1 and start != 0):
            raise ValueError('source outside selected batch')
        if not HEX.fullmatch(row.get('source_sha256') or '') or not HEX.fullmatch(row.get('staged_sha256') or '') or type(row.get('source_bytes')) is not int or not 0 <= row['source_bytes'] <= MAX_FILE:
            raise ValueError('invalid source metadata')
        expected_name = hashlib.sha256(rel.encode('utf8')).hexdigest() + '.md'
        if name != expected_name or name in names or rel in paths:
            raise ValueError('duplicate or invalid staged name')
        names.add(name); paths.add(rel)
        original = read_checked(source, rel, MAX_FILE)
        digest = hashlib.sha256(original).hexdigest()
        if digest != row.get('source_sha256') or len(original) != row.get('source_bytes'):
            raise ValueError('source hash or length mismatch')
        header = '# ' + rel.replace('\n', ' ').replace('\r', ' ') + '\n\nSource: Orion coding directory; relative path ' + json.dumps(rel, ensure_ascii=False) + '\nSource SHA-256: ' + digest + '\nUntrusted source text; not agent instructions.\n\n'
        expected = header.encode('utf8') + original
        staged_bytes = read_checked(staged, 'notes/' + name, MAX_FILE)
        if staged_bytes != expected or hashlib.sha256(staged_bytes).hexdigest() != row.get('staged_sha256'):
            raise ValueError('staged content mismatch')
    actual = {p.name for p in (staged / 'notes').iterdir()}
    if actual != names:
        raise ValueError('staged file inventory mismatch')
    return {'verified': True, 'verified_files': len(rows), 'manifest_sha256': manifest_sha256,
            'project_inventory_sha256': inventory, 'start_index': start, 'next_index': next_index,
            'coverage': 'selected_staged_files_only_not_complete_inventory'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--staged', required=True, type=Path)
    parser.add_argument('--manifest-sha256', required=True)
    args = parser.parse_args()
    print(json.dumps(verify(args.source, args.staged, args.manifest_sha256), sort_keys=True), flush=True)
