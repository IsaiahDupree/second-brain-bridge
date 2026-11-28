#!/usr/bin/env python3
"""Register an allowed staged second-brain source and pinned Orion builder."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for data in iter(lambda: f.read(1024 * 1024), b''):
            h.update(data)
    return h.hexdigest()


def register(registry: Path, source: Path, builder: Path, old_hash: str, builder_hash: str, receipt: Path, source_id: str = 'claude-code-mac') -> dict:
    if source_id not in ('claude-code-mac','obsidian-conversations','obsidian-memory','obsidian-full'):
        raise ValueError('unsupported source id')
    if any(not path.is_absolute() or path.resolve(strict=True) != path or path.is_symlink() for path in (registry, source, builder)):
        raise ValueError('registered paths must be absolute and free of links')
    if not source.is_dir() or not builder.is_file() or not registry.is_file() or receipt.exists() or not receipt.parent.is_dir():
        raise ValueError('registered paths or receipt are invalid')
    if source in builder.parents or sha(builder) != builder_hash:
        raise ValueError('builder pin mismatch or builder inside source')
    raw = registry.read_bytes()
    if hashlib.sha256(raw).hexdigest() != old_hash:
        raise ValueError('registry changed; inspect it before registering')
    data = json.loads(raw)
    if data.get('schema_version') != '1.0' or source_id in data.get('vaults', {}) or 'claude-code-orion' not in data.get('vaults', {}):
        raise ValueError('unexpected registry state')
    entry = data['vaults']['claude-code-orion'].copy()
    entry.update(source_root=str(source), builder_path=str(builder), builder_sha256=builder_hash, invalid_utf8='strict')
    data['vaults'][source_id] = entry
    encoded = (json.dumps(data, indent=2) + '\n').encode()
    backup = registry.with_name('knowledge-index-projects-' + old_hash + '.json')
    if backup.exists():
        if sha(backup) != old_hash:
            raise ValueError('existing backup hash mismatch')
    else:
        with backup.open('xb') as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
    fd, name = tempfile.mkstemp(prefix='.registry-', dir=registry.parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(encoded)
            f.flush()
            os.fsync(f.fileno())
        if sha(registry) != old_hash:
            raise RuntimeError('registry changed before replacement')
        os.replace(name, registry)
    finally:
        Path(name).unlink(missing_ok=True)
    result = {'previous_sha256': old_hash, 'registry_sha256': hashlib.sha256(encoded).hexdigest(),
              'builder_sha256': builder_hash, 'source_id': source_id, 'sources': sorted(data['vaults'])}
    fd = os.open(receipt, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as f:
        f.write(json.dumps(result) + '\n')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('registry', 'source', 'builder', 'receipt'):
        parser.add_argument('--' + arg, type=Path, required=True)
    parser.add_argument('--old-hash', required=True)
    parser.add_argument('--builder-hash', required=True)
    parser.add_argument('--source-id', choices=('claude-code-mac','obsidian-conversations','obsidian-memory','obsidian-full'), default='claude-code-mac')
    a = parser.parse_args()
    print(json.dumps(register(a.registry, a.source, a.builder, a.old_hash, a.builder_hash, a.receipt, a.source_id)))
