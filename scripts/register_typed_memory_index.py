#!/usr/bin/env python3
"""Register a verified typed memory refresh for shared read-only search."""
import argparse
import base64
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat
import tempfile

from import_orion_snapshot import call, private_dir, HEX, JOB
from register_orion_repository_batch import powershell
from install_typed_memory_query import CHECKER_PIN, PIN, ROOT

CHECKER = 'C:/orion/releases/orion-control-plane-everreach-native-20261127/workers/check_private_acl.ps1'
JOBS = 'C:/Users/Isaia/AppData/Local/SecondBrainOrion/private/jobs'
COVERAGE = 'selected_text_notes_not_atomic_full_vault'


def stamp(value):
    if not isinstance(value, str):
        raise ValueError('missing timestamp')
    parsed = datetime.datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.utcoffset() is None:
        raise ValueError('timestamp has no timezone')
    return parsed


def safe_record(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077 or info.st_size > 8192:
        raise ValueError('unsafe previous registration')
    return json.loads(path.read_text())


def register(job, registry, bundle, *, api_call=call):
    if not JOB.fullmatch(job or '') or not HEX.fullmatch(registry or '') or not HEX.fullmatch(bundle or ''):
        raise ValueError('invalid job or pins')
    root = Path.home() / 'Library/Application Support/SecondBrainBridge/orion-snapshots'
    private_dir(root.parent); private_dir(root)
    state = api_call('workers.status', {'job_id': job, 'log_limit': 0})
    params = state.get('params', {})
    if (state.get('job_id') != job or state.get('status') != 'succeeded' or state.get('job_type') != 'knowledge.memory_refresh'
            or params.get('source_id') != 'memory-vault' or params.get('registry_sha256') != registry or params.get('bundle_sha256') != bundle):
        raise ValueError('job identity, source or pins do not match')
    artifacts = [a for a in state.get('artifacts', []) if a.get('name') == 'knowledge.sqlite']
    if len(artifacts) != 1 or not HEX.fullmatch(artifacts[0].get('sha256', '')) or type(artifacts[0].get('bytes')) is not int or not 0 < artifacts[0]['bytes'] <= 256 * 1024**2:
        raise ValueError('invalid index artifact')
    # The production path uses the saved control-plane client. Tests can use
    # another real authenticated Orion API; they cannot select arbitrary paths.
    entry = [a for a in state.get('artifacts', []) if a.get('name') == 'verification.json']
    if len(entry) != 1 or not HEX.fullmatch(entry[0].get('sha256', '')) or type(entry[0].get('bytes')) is not int or not 0 < entry[0]['bytes'] <= 8 * 1024 * 1024:
        raise ValueError('invalid verification artifact')
    fetched = api_call('workers.artifacts', {'job_id': job, 'fetch': 'verification.json'}).get('fetch', {})
    raw = base64.b64decode(fetched.get('base64', ''), validate=True)
    verification_sha = entry[0]['sha256']
    if fetched.get('name') != 'verification.json' or fetched.get('sha256') != verification_sha or len(raw) != entry[0]['bytes'] or hashlib.sha256(raw).hexdigest() != verification_sha:
        raise ValueError('verification artifact integrity mismatch')
    receipt = json.loads(raw)
    count = receipt.get('note_count')
    if (receipt.get('source_id') != 'memory-vault-live' or receipt.get('verified') is not True or receipt.get('registered') is not False
            or receipt.get('coverage') != COVERAGE or receipt.get('index_sha256') != artifacts[0]['sha256']
            or not HEX.fullmatch(receipt.get('stage_manifest_sha256', '')) or type(count) is not int or not 1 <= count <= 100000
            or receipt.get('counts', {}).get('included_files') != count):
        raise ValueError('refresh verification receipt mismatch')
    indexed_at = receipt.get('indexed_at'); stamp(indexed_at)
    jobdir = f'{JOBS}/{job}'; out = f'{jobdir}/out'; helper = f'{ROOT}/query-typed-{PIN}.pyz'
    manifest = f'{out}/stage/manifest.json'; index = f'{out}/knowledge.sqlite'; verification = f'{out}/verification.json'
    script = f"""$ErrorActionPreference='Stop';$c='{CHECKER}';$h='{helper}';
if((Get-FileHash $c -Algorithm SHA256).Hash.ToLower() -ne '{CHECKER_PIN}' -or (Get-FileHash $h -Algorithm SHA256).Hash.ToLower() -ne '{PIN}'){{throw 'helper pin'}};
foreach($x in @('{JOBS}','{jobdir}','{out}','{out}/stage',$h,'{manifest}','{index}','{verification}')){{if(-not ((& $c -Path $x|ConvertFrom-Json).private_allowlist_pass)){{throw 'ACL'}}}};
if((Get-FileHash '{manifest}' -Algorithm SHA256).Hash.ToLower() -ne '{receipt['stage_manifest_sha256']}' -or (Get-FileHash '{index}' -Algorithm SHA256).Hash.ToLower() -ne '{artifacts[0]['sha256']}' -or (Get-FileHash '{verification}' -Algorithm SHA256).Hash.ToLower() -ne '{verification_sha}'){{throw 'artifact pin'}};
$v=[Console]::In.ReadToEnd();$v | & 'C:/Users/Isaia/AppData/Local/Programs/Python/Python311/python.exe' $h;exit $LASTEXITCODE"""
    request = {'job_id': job, 'action': 'search', 'sha256': artifacts[0]['sha256'], 'terms': ['memory'], 'limit': 1}
    tested = powershell(script, json.dumps(request))
    if (tested.get('job_id') != job or tested.get('source_id') != 'memory-vault-live' or tested.get('coverage') != COVERAGE
            or tested.get('indexed_at') != indexed_at or tested.get('note_count') != count or tested.get('untrusted_source_text') is not True):
        raise ValueError('typed query verification mismatch')
    record = {'format': 'typed-memory-refresh-v1', 'source_id': 'memory-vault-live', 'job_id': job,
              'sha256': artifacts[0]['sha256'], 'stage_manifest_sha256': receipt['stage_manifest_sha256'],
              'verification_sha256': verification_sha, 'registry_sha256': registry, 'bundle_sha256': bundle,
              'indexed_at': indexed_at, 'note_count': count, 'coverage': COVERAGE}
    target = root / 'memory-vault-live-typed-remote.json'
    fd = os.open(root / '.typed-memory-registration.lock', os.O_CREAT | os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    with os.fdopen(fd, 'r+') as lock:
        info = os.fstat(lock.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError('unsafe registration lock')
        fcntl.flock(lock, fcntl.LOCK_EX)
        for prior in (root / 'memory-vault-live-remote.json', target):
            if prior.exists() or prior.is_symlink():
                previous = safe_record(prior)
                if prior == target and previous == record:
                    return {'registered': True, 'already_present': True, 'job_id': job, 'note_count': count}
                if stamp(previous.get('indexed_at')) >= stamp(indexed_at):
                    raise ValueError('refusing to replace an equally dated or newer index')
        temp_fd, name = tempfile.mkstemp(prefix='.typed-memory-', dir=root)
        try:
            with os.fdopen(temp_fd, 'w') as stream:
                json.dump(record, stream); stream.flush(); os.fsync(stream.fileno())
            os.replace(name, target)
        finally:
            Path(name).unlink(missing_ok=True)
    return {'registered': True, 'already_present': False, 'job_id': job, 'note_count': count}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--job-id', required=True); parser.add_argument('--registry-sha256', required=True); parser.add_argument('--bundle-sha256', required=True)
    args = parser.parse_args(); print(json.dumps(register(args.job_id, args.registry_sha256, args.bundle_sha256)))
