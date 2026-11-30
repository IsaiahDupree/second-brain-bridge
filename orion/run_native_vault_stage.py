#!/usr/bin/env python3
"""Run a pinned vault staging client in native Windows on Orion."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

PYTHON='/mnt/c/Users/Isaia/AppData/Local/Programs/Python/Python311/python.exe'
HEX=re.compile(r'[a-f0-9]{64}\Z')


def win(path):
    value=str(path)
    if not value.startswith('/mnt/c/') or any(c in value for c in ('\x00','\n','\r','\\')):raise ValueError('invalid C-drive path')
    return 'C:\\'+value[len('/mnt/c/'):].replace('/','\\')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--client',type=Path,required=True);p.add_argument('--client-sha256',required=True)
    p.add_argument('--token',type=Path,required=True);p.add_argument('--destination',type=Path,required=True);p.add_argument('--port',type=int,required=True);p.add_argument('--timeout',type=int,default=1800)
    a=p.parse_args()
    if not HEX.fullmatch(a.client_sha256 or '') or a.client.is_symlink() or not a.client.is_file() or hashlib.sha256(a.client.read_bytes()).hexdigest()!=a.client_sha256:raise ValueError('client pin mismatch')
    if not 1024<=a.port<=65535 or not 1<=a.timeout<=3600 or a.destination.exists() or a.destination.is_symlink():raise ValueError('invalid staging target')
    cmd=[PYTHON,win(a.client),'--base',f'http://127.0.0.1:{a.port}','--token-file',win(a.token),'--destination',win(a.destination),'--timeout',str(a.timeout)]
    result=subprocess.run(cmd,capture_output=True,text=True,timeout=a.timeout+60)
    if result.returncode:raise RuntimeError('native staging failed: '+result.stderr[-2000:])
    summary=json.loads(result.stdout)
    if summary.get('coverage')!='selected_text_notes_not_atomic_full_vault' or not HEX.fullmatch(summary.get('manifest_sha256','')):raise ValueError('invalid stage receipt')
    print(json.dumps(summary,sort_keys=True),flush=True)
