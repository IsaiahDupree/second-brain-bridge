#!/usr/bin/env python3
"""Stage Mac Claude Code sessions in an ACL-checked Orion directory.

The authenticated SFTP channel transports bytes without a local archive or
compression. Links are skipped unless explicitly constrained to matching paths
under a real archive root. Run normalization and indexing on Orion. A failed or
changed transfer must not be registered as an index source.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess

SESSION = re.compile(r'[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}\.jsonl\Z')
COMPONENT = re.compile(r'[A-Za-z0-9._-]+\Z')
REMOTE_PARENT = '/C:/Users/Isaia/AppData/Local/SecondBrainOrion/private/claude-indexing-20261127'
WINDOWS_PARENT = 'C:\\Users\\Isaia\\AppData\\Local\\SecondBrainOrion\\private\\claude-indexing-20261127'
CHECKER = 'C:\\orion\\releases\\orion-control-plane-secondbrain-20261127-v5\\workers\\check_private_acl.ps1'
MAX_FILES = 5000
MAX_TOTAL = 4 * 1024**3


def inventory(root: Path, archive_roots: list[Path] | None = None) -> tuple[list[dict], list[dict]]:
    if not root.is_absolute() or root.is_symlink() or not root.is_dir() or root.resolve() != root:
        raise ValueError('source must be an absolute real directory')
    archive_roots = archive_roots or []
    for archive_root in archive_roots:
        if not archive_root.is_absolute() or archive_root.is_symlink() or not archive_root.is_dir() or archive_root.resolve() != archive_root:
            raise ValueError('archive root must be an absolute real directory')
    files, skipped, seen = [], [], set()
    def fail(error):
        raise error
    for current, dirs, names in os.walk(root, topdown=True, followlinks=False, onerror=fail):
        base = Path(current)
        kept = []
        for name in sorted(dirs):
            path = base / name
            if path.is_symlink():
                skipped.append({'path': path.relative_to(root).as_posix(), 'reason': 'linked_directory'})
            else:
                kept.append(name)
        dirs[:] = kept
        for name in sorted(names):
            if not SESSION.fullmatch(name):
                continue
            path = base / name
            rel = path.relative_to(root).as_posix()
            if any(not COMPONENT.fullmatch(x) or x in ('.', '..') for x in rel.split('/')):
                raise ValueError('unsupported path component')
            key = rel.casefold()
            if key in seen:
                raise ValueError('case-colliding session paths')
            seen.add(key)
            st = path.lstat()
            link_info = None
            if stat.S_ISLNK(st.st_mode):
                if not archive_roots:
                    skipped.append({'path': rel, 'reason': 'linked_session_not_followed'})
                    continue
                try:
                    target = path.resolve(strict=True)
                    if not any(target.is_relative_to(archive_root) and target == (archive_root / rel).resolve() for archive_root in archive_roots):
                        raise ValueError('linked session does not match archive path')
                    link_info = {'link_target': str(target), 'link_mtime_ns': st.st_mtime_ns, 'link_dev': st.st_dev, 'link_ino': st.st_ino}
                    st = target.stat()
                except FileNotFoundError:
                    skipped.append({'path': rel, 'reason': 'linked_session_missing'})
                    continue
            if not stat.S_ISREG(st.st_mode):
                skipped.append({'path': rel, 'reason': 'not_regular'})
                continue
            files.append({'path': rel, 'size': st.st_size, 'mtime_ns': st.st_mtime_ns, 'dev': st.st_dev, 'ino': st.st_ino, **(link_info or {})})
            if len(files) > MAX_FILES or sum(x['size'] for x in files) > MAX_TOTAL:
                raise ValueError('transfer bound exceeded')
    return files, skipped


def powershell(script: str) -> object:
    encoded = base64.b64encode(script.encode('utf-16le')).decode('ascii')
    result = subprocess.run(['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10', 'orion',
                             'powershell', '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded],
                            capture_output=True, timeout=180, check=True)
    return json.loads(result.stdout.decode('utf-8-sig'))


def verify_parent() -> None:
    result = powershell("$ErrorActionPreference='Stop'; & '" + CHECKER + "' -Path '" + WINDOWS_PARENT + "'")
    if result.get('private_allowlist_pass') is not True:
        raise RuntimeError('Orion staging parent failed the strict ACL allowlist')


def stage(root: Path, receipt: Path, archive_roots: list[Path] | None = None) -> dict:
    if not receipt.is_absolute() or receipt.exists() or not receipt.parent.is_dir() or receipt.parent.is_symlink():
        raise ValueError('receipt must be a new file in a private directory')
    parent_info = receipt.parent.stat()
    if parent_info.st_uid != os.getuid() or parent_info.st_mode & 0o077:
        raise ValueError('receipt parent must be owner-only')
    files, skipped = inventory(root, archive_roots)
    if not files:
        raise ValueError('no regular session files available')
    verify_parent()
    name = 'claude-mac-' + secrets.token_hex(8)
    remote = REMOTE_PARENT + '/' + name
    dirs = sorted({str(Path(x['path']).parent).replace('\\', '/') for x in files} - {'.'}, key=lambda x: (x.count('/'), x))
    lines = [f'mkdir "{remote}"'] + [f'mkdir "{remote}/{d}"' for d in dirs]
    lines += [f'put "{root / f["path"]}" "{remote}/{f["path"]}"' for f in files]
    # All path components are restricted above; the home root must also be safe
    # for SFTP batch quoting, which is not a shell quoting syntax.
    if any(x in str(root) for x in ('"', '\\', '\n', '\r')):
        raise ValueError('source root is unsafe for SFTP batch')
    result = subprocess.run(['sftp', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10', '-b', '-', 'orion'],
                            input=('\n'.join(lines)+'\n').encode(), capture_output=True, timeout=3600)
    if result.returncode:
        raise RuntimeError('SFTP transfer failed; unregistered staging directory retained for inspection')
    for record in files:
        path = root / record['path']
        st = path.lstat()
        if 'link_target' in record:
            if not stat.S_ISLNK(st.st_mode) or (st.st_mtime_ns, st.st_dev, st.st_ino) != (record['link_mtime_ns'], record['link_dev'], record['link_ino']) or str(path.resolve(strict=True)) != record['link_target']:
                raise RuntimeError('source link changed during transfer; staging directory was not registered')
            st = path.stat()
        if not stat.S_ISREG(st.st_mode) or (st.st_size, st.st_mtime_ns, st.st_dev, st.st_ino) != (record['size'], record['mtime_ns'], record['dev'], record['ino']):
            raise RuntimeError('source changed during transfer; staging directory was not registered')
    win = WINDOWS_PARENT + '\\' + name
    ps = ("$ErrorActionPreference='Stop'; $root='" + win + "'; $acl=(& '" + CHECKER + "' -Path $root -Recurse | ConvertFrom-Json); "
          "if (-not $acl.private_allowlist_pass) { throw 'staging ACL rejected' }; "
          "$items=@(Get-ChildItem -LiteralPath $root -File -Recurse | ForEach-Object { "
          "[pscustomobject]@{path=$_.FullName.Substring($root.Length+1).Replace('\\','/'); size=$_.Length} }); "
          "[pscustomobject]@{private_allowlist_pass=$true;files=$items} | ConvertTo-Json -Depth 5 -Compress")
    verified = powershell(ps)
    actual = {x['path']: x['size'] for x in verified.get('files', [])}
    expected = {x['path']: x['size'] for x in files}
    if verified.get('private_allowlist_pass') is not True or actual != expected:
        raise RuntimeError('Orion file inventory does not match the transfer')
    record = {'source_root': str(root), 'archive_roots': [str(p) for p in archive_roots or []], 'orion_staging_root': win, 'file_count': len(files),
              'bytes': sum(x['size'] for x in files), 'skipped': skipped, 'files': files,
              'transport': 'authenticated_sftp', 'source_stability': 'size_mtime_device_inode',
              'verification': 'private_acl_and_matching_relative_paths_and_sizes', 'registered': False}
    fd = os.open(receipt, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as f:
        json.dump(record, f, indent=2)
    return {k: record[k] for k in ('file_count','bytes','orion_staging_root','verification','registered')} | {'skipped_count': len(skipped)}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-root', type=Path, required=True)
    parser.add_argument('--archive-root', type=Path, action='append', help='explicit real archive root containing matching relative session paths; repeat for multiple roots')
    parser.add_argument('--receipt', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(stage(args.source_root, args.receipt, args.archive_root)))
