#!/usr/bin/env python3
"""Atomically rebind only the registered Mac Claude Code staged source."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile


def digest(data):
    return hashlib.sha256(data).hexdigest()


def rebind(registry: Path, source: Path, expected_hash: str, expected_source: str, receipt: Path):
    if any(not p.is_absolute() or p.is_symlink() or p.resolve(strict=True) != p for p in (registry, source)):
        raise ValueError('registry and source must be real absolute paths')
    if not registry.is_file() or not source.is_dir() or receipt.exists() or not receipt.parent.is_dir():
        raise ValueError('invalid registry, source or receipt')
    raw = registry.read_bytes()
    if digest(raw) != expected_hash:
        raise ValueError('registry changed')
    data = json.loads(raw)
    entry = data.get('vaults', {}).get('claude-code-mac')
    if data.get('schema_version') != '1.0' or not isinstance(entry, dict) or entry.get('source_root') != expected_source:
        raise ValueError('registered source changed')
    entry['source_root'] = str(source)
    encoded = (json.dumps(data, indent=2) + '\n').encode()
    backup = registry.with_name('knowledge-index-projects-' + expected_hash + '.json')
    if backup.exists():
        if digest(backup.read_bytes()) != expected_hash:
            raise ValueError('backup hash mismatch')
    else:
        with backup.open('xb') as f:
            f.write(raw); f.flush(); os.fsync(f.fileno())
    fd, name = tempfile.mkstemp(prefix='.registry-', dir=registry.parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(encoded); f.flush(); os.fsync(f.fileno())
        if digest(registry.read_bytes()) != expected_hash:
            raise RuntimeError('registry changed before replacement')
        os.replace(name, registry)
    finally:
        Path(name).unlink(missing_ok=True)
    result = {'previous_sha256': expected_hash, 'registry_sha256': digest(encoded),
              'previous_source': expected_source, 'source': str(source), 'builder_sha256': entry['builder_sha256']}
    fd = os.open(receipt, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as f:
        json.dump(result, f)
    return result


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ('registry', 'source', 'receipt'):
        p.add_argument('--' + arg, type=Path, required=True)
    p.add_argument('--expected-hash', required=True)
    p.add_argument('--expected-source', required=True)
    a = p.parse_args()
    print(json.dumps(rebind(a.registry, a.source, a.expected_hash, a.expected_source, a.receipt)))
