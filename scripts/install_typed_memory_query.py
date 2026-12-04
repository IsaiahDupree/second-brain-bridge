#!/usr/bin/env python3
"""Install the pinned typed memory query helper into the private Orion area."""
import base64
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'orion'))
from prepare_typed_memory_query import prepare

PIN = 'c73db572105d3c63e7ed176bf71b907c64916b8ee73177d42e01ec2066b532e4'
CHECKER_PIN = '89d3f3eb1fc188b8f0458abf73a9546ba6451e1e24f9de27f091762a5738ff5a'
ROOT = 'C:/Users/Isaia/AppData/Local/SecondBrainOrion/private/claude-indexing-20261127/memory-refresh-20261130-v1'


def powershell(script):
    command = base64.b64encode(script.encode('utf-16le')).decode('ascii')
    result = subprocess.run(['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=5', 'orion', 'powershell', '-NoProfile', '-NonInteractive', '-EncodedCommand', command], capture_output=True, text=True, timeout=60)
    if result.returncode:
        raise RuntimeError('Orion helper installation or ACL verification failed')
    return json.loads(result.stdout)


def install():
    stage = f'{ROOT}/.typed-query-{uuid.uuid4().hex}.pyz'
    target = f'{ROOT}/query-typed-{PIN}.pyz'
    checker = 'C:/orion/releases/orion-control-plane-everreach-native-20261127/workers/check_private_acl.ps1'
    check = f"if((Get-FileHash '{checker}' -Algorithm SHA256).Hash.ToLower() -ne '{CHECKER_PIN}'){{throw 'checker pin'}};if(-not ((& '{checker}' -Path '{ROOT}'|ConvertFrom-Json).private_allowlist_pass)){{throw 'root ACL'}}"
    powershell(f"$ErrorActionPreference='Stop';{check};@{{ok=$true}}|ConvertTo-Json -Compress")
    with tempfile.TemporaryDirectory(prefix='typed-memory-query-') as directory:
        bundle = Path(directory).resolve() / 'query.pyz'
        if prepare(bundle)['sha256'] != PIN or hashlib.sha256(bundle.read_bytes()).hexdigest() != PIN:
            raise ValueError('local helper pin mismatch')
        transfer = subprocess.run(['sftp', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=5', '-b', '-', 'orion'], input=f'put "{bundle}" "/{stage}"\n', capture_output=True, text=True, timeout=60)
        if transfer.returncode:
            raise RuntimeError('Orion helper transfer failed')
    script = f"""$ErrorActionPreference='Stop';{check};$s='{stage}';$t='{target}';
if((Get-FileHash $s -Algorithm SHA256).Hash.ToLower() -ne '{PIN}' -or -not ((& '{checker}' -Path $s|ConvertFrom-Json).private_allowlist_pass)){{throw 'staged helper'}};
try{{[System.IO.File]::Move($s,$t)}}catch [System.IO.IOException]{{if(-not (Test-Path -LiteralPath $t)){{throw}};Remove-Item -LiteralPath $s}}
if((Get-FileHash $t -Algorithm SHA256).Hash.ToLower() -ne '{PIN}' -or -not ((& '{checker}' -Path $t|ConvertFrom-Json).private_allowlist_pass)){{throw 'installed helper'}};
@{{installed=$true;sha256='{PIN}';private_acl_verified=$true}}|ConvertTo-Json -Compress"""
    return powershell(script)


if __name__ == '__main__':
    print(json.dumps(install()))
