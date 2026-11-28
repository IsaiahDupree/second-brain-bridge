#!/usr/bin/env python3
"""Register one verified Orion graph index for read-only remote queries."""
import argparse
import json
import os
from pathlib import Path
import tempfile

from import_orion_snapshot import call, private_dir, HEX, JOB
from import_orion_projection import fetch


def register(job: str, registry: str, builder: str) -> dict:
    if not JOB.fullmatch(job) or not HEX.fullmatch(registry) or not HEX.fullmatch(builder):
        raise ValueError('invalid job or pins')
    base = Path.home() / 'Library/Application Support/SecondBrainBridge'
    root = base / 'orion-snapshots'; vault = base / 'projections/Obsidian-20261127-full-v1'
    for p in (base, root, vault): private_dir(p)
    state = call('workers.status', {'job_id': job, 'log_limit': 0})
    params = state.get('params', {})
    if state.get('status') != 'succeeded' or state.get('job_type') != 'knowledge.vault_index' or params.get('vault_id') != 'obsidian-full' or params.get('registry_sha256') != registry or params.get('builder_sha256') != builder:
        raise ValueError('job identity or pins mismatch')
    artifacts = [x for x in state.get('artifacts', []) if x.get('name') == 'knowledge.sqlite']
    if len(artifacts) != 1 or not HEX.fullmatch(artifacts[0].get('sha256', '')) or type(artifacts[0].get('bytes')) is not int or not 0 < artifacts[0]['bytes'] <= 256 * 1024**2:
        raise ValueError('invalid artifact')
    raw, _ = fetch(job, state, 'projection-coverage.json')
    coverage = json.loads(raw)
    if type(coverage.get('projection_files')) is not int or not 0 < coverage['projection_files'] <= 100000:
        raise ValueError('invalid projection coverage')
    record = {'source_id':'obsidian-full', 'job_id':job, 'sha256':artifacts[0]['sha256'],
              'bytes':artifacts[0]['bytes'], 'indexed_at':coverage['indexed_at'], 'note_count':coverage['projection_files'],
              'vault':'Obsidian-20261127-full-v1', 'coverage':'dated_partial_obsidian_projection'}
    target = root / 'obsidian-full-remote.json'
    if target.exists():
        info = target.lstat()
        if target.is_symlink() or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError('unsafe existing registration')
        previous = json.loads(target.read_text())
        if previous != record:
            raise ValueError('different registration exists; inspect before replacing')
        return record
    fd, temporary = tempfile.mkstemp(prefix='.remote-', dir=root)
    try:
        with os.fdopen(fd, 'w') as f:
            json.dump(record, f); f.flush(); os.fsync(f.fileno())
        os.link(temporary, target)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return record


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--job-id', required=True); p.add_argument('--registry-sha256', required=True); p.add_argument('--builder-sha256', required=True)
    a = p.parse_args(); print(json.dumps(register(a.job_id, a.registry_sha256, a.builder_sha256)))
