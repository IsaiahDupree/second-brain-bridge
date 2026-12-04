#!/usr/bin/env python3
"""Prepare an ACL-checked Orion repository-index destination from WSL."""
import argparse
import base64
import json
import re
import subprocess

HEX=re.compile(r'[a-f0-9]{64}\Z')
STAGES={'e48fbc5b','8e7a05f7','85fa3d3b'}


def command(batch,stage,manifest):
    if type(batch) is not int or not 0<=batch<=100000 or stage not in STAGES or not isinstance(manifest,str) or not HEX.fullmatch(manifest):raise ValueError('invalid fixed source identity')
    return f"""$ErrorActionPreference='Stop';$ProgressPreference='SilentlyContinue';$p='C:\\Users\\Isaia\\AppData\\Local\\SecondBrainOrion\\private\\claude-indexing-20261127';$s=Join-Path $p 'repository-batch{batch}-{stage}';$d=Join-Path $p 'repository-index-batch{batch}';$b=Join-Path $p 'repository-build-index-v1.py';$c='C:\\orion\\releases\\orion-control-plane-everreach-native-20261127\\workers\\check_private_acl.ps1';if((Get-FileHash $c -Algorithm SHA256).Hash.ToLower() -ne '89d3f3eb1fc188b8f0458abf73a9546ba6451e1e24f9de27f091762a5738ff5a'){{throw 'checker pin'}};if((Get-FileHash $b -Algorithm SHA256).Hash.ToLower() -ne 'a896a94ab221ff817c02aff3cfaedb5ebbf2b6438fbc733e2330fff314473cbf'){{throw 'builder pin'}};if((Get-FileHash (Join-Path $s 'manifest.json') -Algorithm SHA256).Hash.ToLower() -ne '{manifest}'){{throw 'manifest hash'}};$a=& $c -Path $s -Recurse|ConvertFrom-Json;if(-not $a.private_allowlist_pass){{throw 'staging ACL'}};if(-not ((& $c -Path $p|ConvertFrom-Json).private_allowlist_pass)){{throw 'parent ACL'}};if(Test-Path -LiteralPath $d){{throw 'output exists'}};New-Item -ItemType Directory -Path $d|Out-Null;if(-not ((& $c -Path $d|ConvertFrom-Json).private_allowlist_pass)){{throw 'output ACL'}};[pscustomobject]@{{stage_private=$true;entries_checked=$a.entries_checked;manifest_verified=$true;output_private=$true}}|ConvertTo-Json -Compress"""


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--batch',type=int,required=True);p.add_argument('--stage',required=True);p.add_argument('--manifest',required=True)
    a=p.parse_args();encoded=base64.b64encode(command(a.batch,a.stage,a.manifest).encode('utf-16le')).decode('ascii')
    binary='/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe'
    result=subprocess.run([binary,'-NoProfile','-NonInteractive','-EncodedCommand',encoded],capture_output=True,text=True,timeout=600)
    if result.returncode:raise RuntimeError('Orion ACL preparation failed')
    data=json.loads(result.stdout)
    if data.get('stage_private') is not True or data.get('manifest_verified') is not True or data.get('output_private') is not True:raise ValueError('invalid ACL preparation result')
    print(json.dumps(data,separators=(',',':')),flush=True)


if __name__=='__main__':main()
