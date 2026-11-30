#!/usr/bin/env python3
"""Switch the folder browser to the verified 2026-11-30 Orion graph snapshot."""
import hashlib
import json
import os
from pathlib import Path
import tempfile

from import_orion_snapshot import call, private_dir
from register_orion_repository_batch import BASE, WINDOWS, CHECKER, CHECKER_HASH, powershell

JOB = 'job_d5120c1fd4e54961924fc57677c09d5d'
PROJECTION = '949e8b26e8d3227397bff3e5bcdeed5c44c78835dd677fe58538aa79c8c2db90'
BROWSER = '53d8b778ffaefcc01c5b7da684f556fd4d1f900de2023f92226488dd632b89bc'
OLD_BROWSER = 'afbfa00a897ad60c9e697b6d566d6e9f181d35b2db1904e33a48db0da801b8b6'
BUILDER = '15f3a9da7ed6403942655d8d1c7f3666f12f0001e41e215c80940f8ac33cad56'
QUERY = 'cac083e2e7b2ac9e98bb3d892eddaa5017a9f99d7cd8e87ccc3a050463429690'
INDEX = 'repository-browser-20261130-v2.sqlite'


def register():
    state = call('agents.status', {'job_id': JOB})
    expected = ['python3', BASE+'repository-browser-builder-15f3a9da.pyz',
                '--source', BASE+'repository-projection-20261130-v4.tar.gz',
                '--source-sha256', PROJECTION, '--output', BASE+INDEX]
    if state.get('job_id') != JOB or state.get('status') != 'completed' or state.get('exit_code') != 0 or state.get('command') != expected:
        raise ValueError('browser build not verified')
    receipt = json.loads(state.get('stdout_tail', '').strip().splitlines()[-1])
    if (receipt.get('format') != 'repository-browser-v1' or receipt.get('projection_sha256') != PROJECTION or
            receipt.get('sha256') != BROWSER or receipt.get('files') != 69997 or receipt.get('folders') != 83):
        raise ValueError('browser receipt mismatch')
    ps = f"""$ErrorActionPreference='Stop';$c='{CHECKER}';if((Get-FileHash $c -Algorithm SHA256).Hash.ToLower() -ne '{CHECKER_HASH}'){{throw 'checker'}};$d='{WINDOWS}';$out=@();foreach($n in @('repository-browser-builder-15f3a9da.pyz','repository-browser-query-cac083e2e7b2.pyz','{INDEX}')){{$x=Join-Path $d $n;if(-not ((& $c -Path $x|ConvertFrom-Json).private_allowlist_pass)){{throw 'private ACL'}};$out+=@{{name=$n;sha256=(Get-FileHash $x -Algorithm SHA256).Hash.ToLower()}}}};@{{files=$out}}|ConvertTo-Json -Depth 5 -Compress"""
    result = powershell(ps)
    if {x['name']: x['sha256'] for x in result.get('files', [])} != {
            'repository-browser-builder-15f3a9da.pyz': BUILDER,
            'repository-browser-query-cac083e2e7b2.pyz': QUERY, INDEX: BROWSER}:
        raise ValueError('browser artifact hash mismatch')
    folder = hashlib.sha256(b'PersonCRM_Mobile').hexdigest()[:16]
    ps_query = f"$ErrorActionPreference='Stop';$q='{WINDOWS}\\repository-browser-query-cac083e2e7b2.pyz';if((Get-FileHash $q -Algorithm SHA256).Hash.ToLower() -ne '{QUERY}'){{throw 'query pin'}};$v=[Console]::In.ReadToEnd();$v | & 'C:\\Users\\Isaia\\AppData\\Local\\Programs\\Python\\Python311\\python.exe' $q;exit $LASTEXITCODE"
    sample = powershell(ps_query, json.dumps({'sha256': BROWSER, 'index': INDEX, 'folder': folder, 'offset': 0, 'limit': 1, 'scope': 'all'}))
    if (sample.get('folder_id') != folder or sample.get('name') != 'PersonCRM_Mobile' or
            sample.get('projection_sha256') != PROJECTION or sample.get('untrusted_source_text') is not True or
            not sample.get('files') or sample['files'][0].get('batch') != 96):
        raise ValueError('independent new-folder read failed')
    base = Path.home()/'Library/Application Support/SecondBrainBridge'
    root = base/'orion-snapshots'
    private_dir(base); private_dir(root)
    target = root/'repository-browser-remote.json'
    stat = target.lstat()
    if target.is_symlink() or stat.st_uid != os.getuid() or stat.st_mode & 0o077:
        raise ValueError('unsafe existing registration')
    old = target.read_bytes()
    current = json.loads(old)
    record = {'format':'repository-browser-v1', 'sha256':BROWSER, 'projection_sha256':PROJECTION,
              'files':69997, 'folders':83, 'job_id':JOB, 'index':INDEX}
    if current == record:
        return {'registered': True, 'already_present': True, 'folders': 83, 'files': 69997}
    if current.get('sha256') != OLD_BROWSER or current.get('projection_sha256') != '9347bc4890d2bf6e49c9124db8fb407021ce57f4b82478887740fc8491008c57':
        raise ValueError('existing registration is not the expected previous snapshot')
    backup = root/'repository-browser-remote-20261130-v1.json'
    try:
        os.link(target, backup)
    except FileExistsError:
        if backup.is_symlink() or backup.read_bytes() != old:
            raise ValueError('existing backup differs')
    fd, temporary = tempfile.mkstemp(prefix='.browser-registration-', dir=root)
    try:
        with os.fdopen(fd, 'w') as f:
            json.dump(record, f); f.flush(); os.fsync(f.fileno())
        now = target.lstat()
        if (now.st_ino, now.st_dev) != (stat.st_ino, stat.st_dev) or target.read_bytes() != old:
            raise ValueError('registration changed during verification')
        os.replace(temporary, target)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return {'registered': True, 'already_present': False, 'folders': 83, 'files': 69997, 'sample_folder': folder}


if __name__ == '__main__':
    print(json.dumps(register()))
