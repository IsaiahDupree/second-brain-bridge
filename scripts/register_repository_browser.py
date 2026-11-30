#!/usr/bin/env python3
"""Register the verified private Orion folder browser for the workbench."""
import json
import os
from pathlib import Path
import re
import tempfile

from import_orion_snapshot import call, private_dir
from register_orion_repository_batch import BASE, WINDOWS, CHECKER, CHECKER_HASH, powershell

JOB='job_a3847f3e93784016abacba21e532bbe2'
PROJECTION='9347bc4890d2bf6e49c9124db8fb407021ce57f4b82478887740fc8491008c57'
BUILDER='15f3a9da7ed6403942655d8d1c7f3666f12f0001e41e215c80940f8ac33cad56'
QUERY='21f934c6c0e18a69e9ab4e4ee420531a6da3774f3a2d5b7e55d087f91ae9ba46'
HEX=re.compile(r'[a-f0-9]{64}\Z')


def register():
    state=call('agents.status',{'job_id':JOB})
    expected=['python3',BASE+'repository-browser-builder-15f3a9da.pyz','--source',BASE+'repository-projection-20261130-v2.tar.gz','--source-sha256',PROJECTION,'--output',BASE+'repository-browser-20261130-v1.sqlite']
    if state.get('job_id')!=JOB or state.get('status')!='completed' or state.get('exit_code')!=0 or state.get('command')!=expected:
        raise ValueError('browser build not verified')
    receipt=json.loads(state.get('stdout_tail','').strip().splitlines()[-1])
    if receipt.get('format')!='repository-browser-v1' or receipt.get('projection_sha256')!=PROJECTION or receipt.get('files')!=55309 or receipt.get('folders')!=69 or not HEX.fullmatch(receipt.get('sha256','')):
        raise ValueError('invalid browser receipt')
    ps=f"""$ErrorActionPreference='Stop';$ProgressPreference='SilentlyContinue';$d='{WINDOWS}';$c='{CHECKER}';if((Get-FileHash $c -Algorithm SHA256).Hash.ToLower() -ne '{CHECKER_HASH}'){{throw 'checker pin'}};$out=@();foreach($n in @('repository-browser-builder-15f3a9da.pyz','repository-browser-query-21f934c6.pyz','repository-browser-20261130-v1.sqlite')){{$x=Join-Path $d $n;if(-not ((& $c -Path $x | ConvertFrom-Json).private_allowlist_pass)){{throw 'ACL'}};$out+=@{{name=$n;sha256=(Get-FileHash $x -Algorithm SHA256).Hash.ToLower()}}}};@{{files=$out;private=$true}}|ConvertTo-Json -Compress"""
    result=powershell(ps); pins={x['name']:x['sha256'] for x in result.get('files',[])}
    if result.get('private') is not True or pins!={'repository-browser-builder-15f3a9da.pyz':BUILDER,'repository-browser-query-21f934c6.pyz':QUERY,'repository-browser-20261130-v1.sqlite':receipt['sha256']}:
        raise ValueError('browser ACL or hash mismatch')
    base=Path.home()/'Library/Application Support/SecondBrainBridge';root=base/'orion-snapshots';private_dir(base);private_dir(root)
    overview=base/'projections/Obsidian-20261130-overview-v1/Second Brain Projection/Repository Snapshots/Projects'
    candidates=sorted(p for p in overview.iterdir() if p.is_file() and not p.is_symlink() and re.search(r' [a-f0-9]{16}\.md\Z',p.name))
    if len(candidates)!=69: raise ValueError('overview hub inventory differs')
    sample=re.search(r' ([a-f0-9]{16})\.md\Z',candidates[0].name).group(1)
    ps_query=f"$ErrorActionPreference='Stop';$q='{WINDOWS}\\repository-browser-query-21f934c6.pyz';if((Get-FileHash $q -Algorithm SHA256).Hash.ToLower() -ne '{QUERY}'){{throw 'query pin'}};$v=[Console]::In.ReadToEnd();$v | & 'C:\\Users\\Isaia\\AppData\\Local\\Programs\\Python\\Python311\\python.exe' $q;exit $LASTEXITCODE"
    sample_result=powershell(ps_query,json.dumps({'sha256':receipt['sha256'],'folder':sample,'offset':0,'limit':1,'scope':'all'}))
    if sample_result.get('folder_id')!=sample or sample_result.get('projection_sha256')!=PROJECTION or sample_result.get('untrusted_source_text') is not True or not sample_result.get('files'):
        raise ValueError('independent folder read failed')
    record={'format':'repository-browser-v1','sha256':receipt['sha256'],'projection_sha256':PROJECTION,'files':55309,'folders':69,'job_id':JOB}
    target=root/'repository-browser-remote.json';fd,tmp=tempfile.mkstemp(prefix='.browser-registration-',dir=root)
    try:
        with os.fdopen(fd,'w') as f:json.dump(record,f);f.flush();os.fsync(f.fileno())
        try:os.link(tmp,target);already=False
        except FileExistsError:
            s=target.lstat()
            if target.is_symlink() or s.st_uid!=os.getuid() or s.st_mode&0o077 or json.loads(target.read_text())!=record:raise ValueError('different browser registration exists')
            already=True
    finally:Path(tmp).unlink(missing_ok=True)
    return {'registered':True,'already_present':already,'folders':69,'files':55309,'sample_folder':sample}


if __name__=='__main__':print(json.dumps(register()))
