#!/usr/bin/env python3
"""Verify one completed Orion engineering-book index and register search."""
import hashlib
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import uuid

from import_orion_snapshot import private_dir
from install_engineering_book_query import CHECKER,ROOT,PIN as QUERY_PIN
from install_typed_memory_query import CHECKER_PIN
from register_orion_repository_batch import powershell

JOB=re.compile(r'wrk_[a-f0-9]{32}\Z');HEX=re.compile(r'[a-f0-9]{64}\Z')


def register(job,index_sha,manifest_sha,previous_job=None):
    if not JOB.fullmatch(job or '') or not HEX.fullmatch(index_sha or '') or not HEX.fullmatch(manifest_sha or ''):raise ValueError('invalid job or pins')
    if previous_job is not None and not JOB.fullmatch(previous_job):raise ValueError('invalid previous job')
    local_root=Path.home()/'Library/Application Support/SecondBrainBridge/orion-snapshots';private_dir(local_root.parent);private_dir(local_root)
    repo=Path(__file__).resolve().parent.parent;task=uuid.uuid4().hex;remote_verifier=f'{ROOT}/.book-verifier-{task}.pyz'
    with tempfile.TemporaryDirectory(prefix='book-verifier-') as d:
        bundle=Path(d).resolve()/'verify.pyz'
        subprocess.run([sys.executable,str(repo/'orion/prepare_engineering_book_verifier.py'),'--output',str(bundle)],capture_output=True,text=True,timeout=10,check=True)
        verifier_sha=hashlib.sha256(bundle.read_bytes()).hexdigest()
        sent=subprocess.run(['sftp','-o','BatchMode=yes','-b','-','orion'],input=f'put "{bundle}" "/{remote_verifier}"\n',capture_output=True,text=True,timeout=60)
        if sent.returncode:raise RuntimeError('verifier transfer failed')
    directory=f'{ROOT}/engineering-book-index-{job}';index=f'{directory}/knowledge.sqlite';manifest=f'{directory}/manifest.json';coverage=f'{directory}/coverage.json';helper=f'{ROOT}/query-engineering-books-{QUERY_PIN}.py'
    try:
        script=f"""$ErrorActionPreference='Stop';$ProgressPreference='SilentlyContinue';$c='{CHECKER}';$v='{remote_verifier}';$h='{helper}';$d='{directory}';
if((Get-FileHash $c -Algorithm SHA256).Hash.ToLower() -ne '{CHECKER_PIN}' -or (Get-FileHash $v -Algorithm SHA256).Hash.ToLower() -ne '{verifier_sha}' -or (Get-FileHash $h -Algorithm SHA256).Hash.ToLower() -ne '{QUERY_PIN}'){{throw 'helper pin'}};
foreach($x in @('{ROOT}',$d,$v,$h,'{index}','{manifest}','{coverage}')){{if(-not ((& $c -Path $x|ConvertFrom-Json).private_allowlist_pass)){{throw 'private ACL'}}}};
$matches=@(Get-Content -LiteralPath 'C:/orion/control/receipts.ndjson' -Tail 500 | Where-Object {{$_ -like '*{job}*' -and $_ -like '*task.engineering_books*'}} | ForEach-Object {{$_|ConvertFrom-Json}} | Where-Object {{$_.status -eq 'success' -and $_.result.job_id -eq '{job}'}});
if($matches.Count -ne 1 -or $matches[0].result.index_sha256 -ne '{index_sha}' -or $matches[0].result.manifest_sha256 -ne '{manifest_sha}'){{throw 'job receipt'}};
& 'C:/Users/Isaia/AppData/Local/Programs/Python/Python311/python.exe' $v --index '{index}' --manifest '{manifest}' --coverage '{coverage}' --index-sha256 '{index_sha}' --manifest-sha256 '{manifest_sha}';exit $LASTEXITCODE"""
        verified=powershell(script)
        if verified.get('verified') is not True or verified.get('index_sha256')!=index_sha or verified.get('source_manifest_sha256')!=manifest_sha:raise ValueError('independent verification failed')
        counts=verified.get('counts',{})
        if counts.get('documents')!=(6 if previous_job else 3) or counts.get('failed_documents')!=0 or type(counts.get('pages')) is not int or not 1<=counts['pages']<=6000 or counts.get('text_pages',0)+counts.get('empty_pages',0)+counts.get('failed_pages',0)!=counts['pages']:raise ValueError('invalid coverage')
        query=f"$ErrorActionPreference='Stop';$h='{helper}';if((Get-FileHash $h -Algorithm SHA256).Hash.ToLower() -ne '{QUERY_PIN}'){{throw 'query pin'}};$v=[Console]::In.ReadToEnd();$v | & 'C:/Users/Isaia/AppData/Local/Programs/Python/Python311/python.exe' $h;exit $LASTEXITCODE"
        found=powershell(query,json.dumps({'job_id':job,'action':'search','sha256':index_sha,'terms':['thermodynamics'],'limit':1}))
        if found.get('job_id')!=job or found.get('note_count')!=counts['pages'] or found.get('indexed_at')!=verified.get('indexed_at') or not found.get('results'):raise ValueError('independent search failed')
        page_id=found['results'][0]['id']
        read=powershell(query,json.dumps({'job_id':job,'action':'read','sha256':index_sha,'id':page_id,'offset':0,'limit':1000}))
        if read.get('id')!=page_id or read.get('note_count')!=counts['pages'] or not isinstance(read.get('body'),str):raise ValueError('independent read failed')
        record={'format':'engineering-book-index-v1','source_id':'engineering-book-pages','job_id':job,'sha256':index_sha,'manifest_sha256':manifest_sha,
                'indexed_at':verified['indexed_at'],'note_count':counts['pages'],'counts':counts,'documents':verified['documents'],'coverage':'selected_engineering_book_pages_text_only_no_ocr'}
        target=local_root/'engineering-book-pages-remote.json';fd,name=tempfile.mkstemp(prefix='.engineering-books-',dir=local_root)
        try:
            with os.fdopen(fd,'w') as f:json.dump(record,f);f.flush();os.fsync(f.fileno())
            lock_path=local_root/'.engineering-books-register.lock'
            lock_fd=os.open(lock_path,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
            try:
                lst=os.fstat(lock_fd)
                if lst.st_uid!=os.getuid() or lst.st_mode&0o077:raise ValueError('unsafe registration lock')
                fcntl.flock(lock_fd,fcntl.LOCK_EX)
                try:
                    if previous_job and not target.exists():raise ValueError('previous registration missing')
                    os.link(name,target);already=False
                except FileExistsError:
                    st=target.lstat()
                    if target.is_symlink() or not target.is_file() or st.st_uid!=os.getuid() or st.st_mode&0o077:raise ValueError('unsafe book registration')
                    old=json.loads(target.read_text())
                    if old==record:already=True
                    else:
                        if not previous_job or old.get('job_id')!=previous_job:raise ValueError('different book registration exists')
                        old_docs=old.get('documents');new_docs=record['documents']
                        if not isinstance(old_docs,list) or len(old_docs)!=3 or not all(d in new_docs for d in old_docs):raise ValueError('previous book coverage not preserved')
                        backup=local_root/('engineering-book-pages-before-'+previous_job+'.json')
                        try:os.link(target,backup)
                        except FileExistsError:
                            bst=backup.lstat()
                            if backup.is_symlink() or bst.st_uid!=os.getuid() or bst.st_mode&0o077 or json.loads(backup.read_text())!=old:raise ValueError('different backup exists')
                        os.replace(name,target);already=False
            finally:os.close(lock_fd)
        finally:Path(name).unlink(missing_ok=True)
        return {'registered':True,'already_present':already,'job_id':job,'counts':counts,'indexed_at':verified['indexed_at'],'sample_page_id':page_id}
    finally:
        try:powershell(f"$ErrorActionPreference='Stop';Remove-Item -LiteralPath '{remote_verifier}' -ErrorAction Stop;@{{ok=$true}}|ConvertTo-Json -Compress")
        except Exception:print('Orion verifier cleanup requires inspection.',file=sys.stderr)


if __name__=='__main__':
    if len(sys.argv) not in (4,5):raise ValueError('expected job ID, index hash, manifest hash and optional previous job ID')
    print(json.dumps(register(*sys.argv[1:])))
