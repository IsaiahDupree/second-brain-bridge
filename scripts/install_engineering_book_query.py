#!/usr/bin/env python3
"""Install the pinned private read-only Orion engineering-book query helper."""
import hashlib
from pathlib import Path
import subprocess
import uuid
from install_typed_memory_query import powershell,CHECKER_PIN

PIN='d20963e48f947a5ce272f67e1edee971040ca62614e043a6d920d1046516c61d'
ROOT='C:/Users/Isaia/AppData/Local/SecondBrainOrion/private/claude-indexing-20261127'
CHECKER='C:/orion/releases/orion-control-plane-everreach-native-20261127/workers/check_private_acl.ps1'


def install():
    local=Path(__file__).resolve().parent.parent/'orion/query_engineering_books.py'
    if hashlib.sha256(local.read_bytes()).hexdigest()!=PIN:raise ValueError('query helper pin mismatch')
    stage=f'{ROOT}/.book-query-{uuid.uuid4().hex}.py';target=f'{ROOT}/query-engineering-books-{PIN}.py'
    check=f"if((Get-FileHash '{CHECKER}' -Algorithm SHA256).Hash.ToLower() -ne '{CHECKER_PIN}'){{throw 'checker'}};if(-not ((& '{CHECKER}' -Path '{ROOT}'|ConvertFrom-Json).private_allowlist_pass)){{throw 'root ACL'}}"
    powershell(f"$ErrorActionPreference='Stop';{check};@{{ok=$true}}|ConvertTo-Json -Compress")
    sent=subprocess.run(['sftp','-o','BatchMode=yes','-b','-','orion'],input=f'put "{local}" "/{stage}"\n',capture_output=True,text=True,timeout=60)
    if sent.returncode:raise RuntimeError('query helper transfer failed')
    script=f"""$ErrorActionPreference='Stop';{check};$s='{stage}';$t='{target}';
if((Get-FileHash $s -Algorithm SHA256).Hash.ToLower() -ne '{PIN}' -or -not ((& '{CHECKER}' -Path $s|ConvertFrom-Json).private_allowlist_pass)){{throw 'staged helper'}};
try{{[System.IO.File]::Move($s,$t)}}catch [System.IO.IOException]{{if(-not (Test-Path -LiteralPath $t)){{throw}};Remove-Item -LiteralPath $s}}
if((Get-FileHash $t -Algorithm SHA256).Hash.ToLower() -ne '{PIN}' -or -not ((& '{CHECKER}' -Path $t|ConvertFrom-Json).private_allowlist_pass)){{throw 'installed helper'}};
@{{installed=$true;sha256='{PIN}';private_acl_verified=$true}}|ConvertTo-Json -Compress"""
    return powershell(script)


if __name__=='__main__':
    import json
    print(json.dumps(install()))
