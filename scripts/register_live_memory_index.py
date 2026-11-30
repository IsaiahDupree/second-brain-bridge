#!/usr/bin/env python3
"""Register one verified, filtered Orion memory snapshot without copying it."""
import hashlib
import json
import os
from pathlib import Path
import tempfile

from import_orion_snapshot import call, private_dir
from register_orion_repository_batch import BASE, WINDOWS, CHECKER, CHECKER_HASH, BUILDER_HASH, powershell

STAGE='job_b361ead519ff421fa82b3159c07c439e'
INDEX='job_94514f638ce241dabc4ad8a823d0a70f'
VERIFY='job_72a900453e974099afb25bd960fcfcca'
CLIENT='c5896c5ad20ced0f456289e01fca1aa130744d695b96f630aa397b00e899e546'
WRAPPER='a84033290ae3ed19fd788e7b168e5935f9a1f46de9a0e5e6a3111d6a1f6a242e'
VERIFIER='d60d96475c20d1d5e61e969868dc3e1ac72a20def605623d0e66a6371f86f749'
QUERY='1ffe780f3dda9c517547e0aef7456103c9c93cc3b916ebdbecd94808907e0fee'
STAGE_HASH='9074eda92c2643ce3ecd878e2cd834cd67a53d9e1cd5da5c63628481206d52ec'
INDEX_HASH='d91fc4bb80f013e42208be0d2141f5cdf054b7413c814bb7c8e6e657c5b57465'
ROOT=BASE+'memory-refresh-20261130-v1/'


def completed(job,command):
    s=call('agents.status',{'job_id':job})
    if s.get('job_id')!=job or s.get('status')!='completed' or s.get('exit_code')!=0 or s.get('command')!=command:raise ValueError('job identity mismatch')
    return json.loads(s['stdout_tail'].strip().splitlines()[-1])


def register():
    stage=completed(STAGE,['python3',ROOT+'run_native_vault_stage.py','--client',ROOT+'stage_live_vault_v2.py','--client-sha256',CLIENT,'--token',ROOT+'token','--destination',ROOT+'source-native-v1','--port','58422','--timeout','1800'])
    index=completed(INDEX,['python3',BASE+'repository-build-index-v1.py','--source',ROOT+'source-native-v1/notes','--output',ROOT+'index/knowledge.sqlite','--source-id','memory-vault-live'])
    checked=completed(VERIFY,['python3',ROOT+'verify-memory-d60d96475c20.pyz','--index',ROOT+'index/knowledge.sqlite','--index-sha256',INDEX_HASH,'--manifest',ROOT+'source-native-v1/manifest.json','--manifest-sha256',STAGE_HASH])
    count=stage.get('counts',{}).get('included_files')
    if (stage.get('manifest_sha256')!=STAGE_HASH or stage.get('coverage')!='selected_text_notes_not_atomic_full_vault' or type(count) is not int or count!=3164 or
        index.get('source_id')!='memory-vault-live' or index.get('format')!='orion-fts-v1' or int(index.get('note_count','-1'))!=count or index.get('lossy_notes')!='0' or
        checked.get('source_id')!='memory-vault-live' or checked.get('index_sha256')!=INDEX_HASH or checked.get('stage_manifest_sha256')!=STAGE_HASH or checked.get('note_count')!=count or checked.get('counts')!=stage['counts']):
        raise ValueError('inconsistent verification receipts')
    ps=f"""$ErrorActionPreference='Stop';$c='{CHECKER}';$p=Join-Path '{WINDOWS}' 'memory-refresh-20261130-v1';if((Get-FileHash $c -Algorithm SHA256).Hash.ToLower() -ne '{CHECKER_HASH}'){{throw 'checker'}};$items=@{{'run_native_vault_stage.py'='{WRAPPER}';'stage_live_vault_v2.py'='{CLIENT}';'verify-memory-d60d96475c20.pyz'='{VERIFIER}';'query-memory-1ffe780f3dda.py'='{QUERY}';'source-native-v1\\manifest.json'='{STAGE_HASH}';'index\\knowledge.sqlite'='{INDEX_HASH}'}};foreach($n in $items.Keys){{$x=Join-Path $p $n;if((Get-FileHash $x -Algorithm SHA256).Hash.ToLower() -ne $items[$n] -or -not ((& $c -Path $x|ConvertFrom-Json).private_allowlist_pass)){{throw 'artifact pin or ACL'}}}};if((Get-FileHash (Join-Path '{WINDOWS}' 'repository-build-index-v1.py') -Algorithm SHA256).Hash.ToLower() -ne '{BUILDER_HASH}'){{throw 'builder pin'}};@{{ok=$true}}|ConvertTo-Json -Compress"""
    if powershell(ps).get('ok') is not True:raise ValueError('artifact verification')
    sample='Shared-Agent-Learnings/45a8222f0305f2ca0fd3ba95.md';identifier=hashlib.sha256(sample.encode()).hexdigest()
    psq=f"$ErrorActionPreference='Stop';$q=Join-Path '{WINDOWS}' 'memory-refresh-20261130-v1\\query-memory-1ffe780f3dda.py';if((Get-FileHash $q -Algorithm SHA256).Hash.ToLower() -ne '{QUERY}'){{throw 'query pin'}};$v=[Console]::In.ReadToEnd();$v | & 'C:\\Users\\Isaia\\AppData\\Local\\Programs\\Python\\Python311\\python.exe' $q;exit $LASTEXITCODE"
    read=powershell(psq,json.dumps({'action':'read','sha256':INDEX_HASH,'id':identifier,'offset':0,'limit':12000}))
    if read.get('id')!=identifier or read.get('note_count')!=count or read.get('source',{}).get('source_relative_path')!=sample or 'Verify Obsidian graph and repository index snapshots separately' not in read.get('body',''):
        raise ValueError('independent fresh note read failed')
    root=Path.home()/'Library/Application Support/SecondBrainBridge/orion-snapshots';private_dir(root.parent);private_dir(root)
    target=root/'memory-vault-live-remote.json';record={'source_id':'memory-vault-live','sha256':INDEX_HASH,'stage_manifest_sha256':STAGE_HASH,'stage_job_id':STAGE,'index_job_id':INDEX,'verify_job_id':VERIFY,'note_count':count,'indexed_at':index['indexed_at'],'coverage':stage['coverage'],'counts':stage['counts']}
    fd,tmp=tempfile.mkstemp(prefix='.memory-registration-',dir=root)
    try:
        with os.fdopen(fd,'w') as f:json.dump(record,f);f.flush();os.fsync(f.fileno())
        try:os.link(tmp,target);already=False
        except FileExistsError:
            if target.is_symlink() or target.stat().st_uid!=os.getuid() or target.stat().st_mode&0o077 or json.loads(target.read_text())!=record:raise ValueError('existing registration differs')
            already=True
    finally:Path(tmp).unlink(missing_ok=True)
    return {'registered':True,'already_present':already,'note_count':count,'sample_id':identifier,'coverage':stage['coverage']}


if __name__=='__main__':print(json.dumps(register()))
