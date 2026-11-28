#!/usr/bin/env python3
"""Append-only backup of small learning-outbox records in private Orion storage.

The client validates each learning or review before sending. Keys contain only
the record kind, record ID, and SHA-256 of its exact bytes; no request can
select a filesystem path. Candidate text is private and must not be logged.
"""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import uuid

KEY = re.compile(r'(candidate|review)-([a-f0-9]{24})-([a-f0-9]{64})\Z')
MAX_BYTES = 32768


def checked_root(root):
    if not root.is_absolute() or root.is_symlink() or not root.is_dir() or root.resolve(strict=True) != root:
        raise ValueError('unsafe backup root')


def checked_file(path, expected_hash):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400 or path.resolve(strict=True) != path or info.st_size > MAX_BYTES:
        raise ValueError('unsafe backup file')
    raw = path.read_bytes()
    if len(raw) != info.st_size or hashlib.sha256(raw).hexdigest() != expected_hash:
        raise ValueError('backup hash mismatch')
    return raw


def handle(root, request):
    checked_root(root)
    if not isinstance(request, dict) or request.get('action') not in ('put', 'get', 'verify', 'list'):
        raise ValueError('invalid action')
    action = request['action']
    if action == 'list':
        if set(request) != {'action'}:
            raise ValueError('invalid request fields')
        keys = sorted(p.name for p in root.iterdir() if KEY.fullmatch(p.name))
        if len(keys) > 2000:
            raise ValueError('backup inventory exceeds limit')
        return {'keys': keys}
    key = request.get('key')
    match = KEY.fullmatch(key) if isinstance(key, str) else None
    if not match or set(request) != ({'action', 'key', 'data'} if action == 'put' else {'action', 'key'}):
        raise ValueError('invalid backup key')
    target = root / key
    if action == 'put':
        data = request['data']
        if not isinstance(data, str) or len(data) > 45000:
            raise ValueError('invalid backup data')
        raw = base64.b64decode(data, validate=True)
        if not raw or len(raw) > MAX_BYTES or hashlib.sha256(raw).hexdigest() != match[3]:
            raise ValueError('backup content mismatch')
        tmp = root / ('.staged-' + uuid.uuid4().hex)
        try:
            with tmp.open('xb') as f:
                f.write(raw)
                f.flush()
                os.fsync(f.fileno())
            try:
                os.link(tmp, target)
                created = True
            except FileExistsError:
                created = False
        finally:
            tmp.unlink(missing_ok=True)
        if checked_file(target, match[3]) != raw:
            raise ValueError('existing backup differs')
    else:
        raw = checked_file(target, match[3])
    result = {'key': key, 'verified': True, 'bytes': len(raw)}
    if action == 'put':
        result['created'] = created
    if action == 'get':
        result['data'] = base64.b64encode(raw).decode('ascii')
    return result


def main():
    request = sys.stdin.buffer.read(50001)
    if len(request) > 50000:
        raise ValueError('request too large')
    root = Path('C:/Users/Isaia/AppData/Local/SecondBrainOrion/private/learning-outbox-backup')
    print(json.dumps(handle(root, json.loads(request)), separators=(',', ':')))


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print(json.dumps({'error': type(error).__name__}), file=sys.stderr)
        sys.exit(1)
