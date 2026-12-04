#!/usr/bin/env python3
"""Submit a scoped Orion engineering-book index and observe its real state."""
import base64
import hashlib
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import uuid

from isolated_memory_refresh_check import ps


def main():
    if len(sys.argv) not in (3,4) or sys.argv[1] not in ('fixture','live') or any(len(x)!=32 or any(c not in '0123456789abcdef' for c in x) for x in sys.argv[2:]):raise ValueError('expected fixture|live and one or two source run IDs')
    mode,source_id=sys.argv[1:3];extra_id=sys.argv[3] if len(sys.argv)==4 else None;here=Path(__file__).resolve().parent;repo=here.parent;task=uuid.uuid4().hex
    parent='C:/Users/Isaia/AppData/Local/SecondBrainOrion/private/knowledge-stage-v4/memory-typed-prep-20261204-a'
    runner=repo/'orion/task_engineering_books.py';rh=hashlib.sha256(runner.read_bytes()).hexdigest()
    rr=f'{parent}/book-runner-{task}.py';rb=f'{parent}/book-builder-{task}.pyz';rt=f'{parent}/book-token-{task}'
    with tempfile.TemporaryDirectory(prefix='orion-book-index-') as tmp:
        root=Path(tmp).resolve();bundle=root/'builder.pyz';token=root/'token';token.write_text(secrets.token_hex(32));token.chmod(0o600)
        subprocess.run([sys.executable,str(repo/'orion/prepare_engineering_book_job.py'),'--output',str(bundle)],capture_output=True,text=True,timeout=10,check=True)
        bh=hashlib.sha256(bundle.read_bytes()).hexdigest()
        batch=f'put "{runner}" "/{rr}"\nput "{bundle}" "/{rb}"\nput "{token}" "/{rt}"\n'
        sent=subprocess.run(['sftp','-o','BatchMode=yes','-b','-','orion'],input=batch,capture_output=True,text=True,timeout=60)
        if sent.returncode:raise RuntimeError('Orion book task transfer failed')
        program=f"""$ErrorActionPreference='Stop';$ProgressPreference='SilentlyContinue';$r='{rr}';$b='{rb}';$t='{rt}';$c='C:/orion/releases/orion-control-plane-everreach-native-20261127/workers/check_private_acl.ps1';
if((Get-FileHash $c -Algorithm SHA256).Hash.ToLower() -ne '89d3f3eb1fc188b8f0458abf73a9546ba6451e1e24f9de27f091762a5738ff5a' -or (Get-FileHash $r -Algorithm SHA256).Hash.ToLower() -ne '{rh}' -or (Get-FileHash $b -Algorithm SHA256).Hash.ToLower() -ne '{bh}'){{throw 'task pin'}};
foreach($x in @($r,$b,$t)){{if(-not ((& $c -Path $x|ConvertFrom-Json).private_allowlist_pass)){{throw 'task ACL'}}}};
& 'C:/Users/Isaia/AppData/Local/Programs/Python/Python311/python.exe' $r '{source_id}' $b '{bh}' $t '{mode}' {"'"+extra_id+"'" if extra_id else ''};exit $LASTEXITCODE"""
        encoded=base64.b64encode(program.encode('utf-16le')).decode('ascii')
        process=subprocess.Popen(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=5','orion','powershell','-NoProfile','-NonInteractive','-EncodedCommand',encoded])
        code=process.wait()
        if code==255:
            print('Orion book job state is unknown; preserve its uploaded task files and inspect the existing job before retrying.',file=sys.stderr,flush=True)
        else:
            cleanup=ps(f"$ErrorActionPreference='Stop';Remove-Item -LiteralPath '{rr}','{rb}','{rt}' -ErrorAction Stop",timeout=30)
            if cleanup.returncode:raise RuntimeError('Orion book task files require cleanup')
        if code:raise SystemExit(code)


if __name__=='__main__':main()
