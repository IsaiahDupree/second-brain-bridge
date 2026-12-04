#!/usr/bin/env python3
"""Stage and observe the scoped Orion Claude Code engineering-agent run."""
import base64
import hashlib
from pathlib import Path
import subprocess
import sys
import uuid


def ps(program,timeout=30):
    encoded=base64.b64encode(program.encode('utf-16le')).decode('ascii')
    return subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=5','orion','powershell','-NoProfile','-NonInteractive','-EncodedCommand',encoded],capture_output=True,text=True,timeout=timeout)


def main():
    if len(sys.argv)>2 or (len(sys.argv)==2 and sys.argv[1]!='--additional'):raise ValueError('optional --additional only')
    runner=Path(__file__).resolve().parent.parent/'orion/claude_engineering_agents.py'
    digest=hashlib.sha256(runner.read_bytes()).hexdigest();task=uuid.uuid4().hex
    parent='C:/Users/Isaia/AppData/Local/SecondBrainOrion/private/claude-indexing-20261127';remote=f'{parent}/engineering-runner-{task}.py'
    batch=f'put "{runner}" "/{remote}"\n'
    sent=subprocess.run(['sftp','-o','BatchMode=yes','-b','-','orion'],input=batch,capture_output=True,text=True,timeout=40)
    if sent.returncode:raise RuntimeError('Orion agent runner transfer failed')
    script=f"""$ErrorActionPreference='Stop';$ProgressPreference='SilentlyContinue';$p='{remote}';$c='C:/orion/releases/orion-control-plane-everreach-native-20261127/workers/check_private_acl.ps1';
if((Get-FileHash $c -Algorithm SHA256).Hash.ToLower() -ne '89d3f3eb1fc188b8f0458abf73a9546ba6451e1e24f9de27f091762a5738ff5a' -or (Get-FileHash $p -Algorithm SHA256).Hash.ToLower() -ne '{digest}'){{throw 'runner pin'}};
foreach($x in @('{parent}',$p)){{if(-not ((& $c -Path $x|ConvertFrom-Json).private_allowlist_pass)){{throw 'private ACL'}}}};
& 'C:/Users/Isaia/AppData/Local/Programs/Python/Python311/python.exe' $p {"'--additional'" if len(sys.argv)==2 else ''};exit $LASTEXITCODE"""
    encoded=base64.b64encode(script.encode('utf-16le')).decode('ascii')
    process=subprocess.Popen(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=5','orion','powershell','-NoProfile','-NonInteractive','-EncodedCommand',encoded])
    result=process.wait()
    if result==255:
        print('Orion agent state is unknown; retain the remote runner and inspect its existing process before retrying.',file=sys.stderr,flush=True)
    else:
        cleanup=ps(f"$ErrorActionPreference='Stop';Remove-Item -LiteralPath '{remote}' -ErrorAction Stop")
        if cleanup.returncode:raise RuntimeError('Orion task runner cleanup needs inspection')
    if result:raise SystemExit(result)


if __name__=='__main__':main()
