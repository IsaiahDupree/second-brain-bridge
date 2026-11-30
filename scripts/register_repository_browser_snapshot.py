#!/usr/bin/env python3
"""Register a completed, source-verified Orion repository folder browser."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

from import_orion_snapshot import call, private_dir
from register_orion_repository_batch import BASE, WINDOWS, CHECKER, CHECKER_HASH, powershell

JOB = re.compile(r'job_[a-f0-9]{32}\Z')
HEX = re.compile(r'[a-f0-9]{64}\Z')
INDEX = re.compile(r'repository-browser-[a-z0-9-]{1,64}\.sqlite\Z')
PROJECTION = re.compile(r'repository-projection-[a-z0-9-]{1,64}\.tar\.gz\Z')
BUILDER = '15f3a9da7ed6403942655d8d1c7f3666f12f0001e41e215c80940f8ac33cad56'
QUERY = 'cac083e2e7b2ac9e98bb3d892eddaa5017a9f99d7cd8e87ccc3a050463429690'
PROJECTOR = '629f8620714bf0ee9d62e20d46a191de8944746f2eb0d1c42158d80887b5c811'


def completed(job):
    if not JOB.fullmatch(job or ''):raise ValueError('invalid job ID')
    state=call('agents.status',{'job_id':job})
    if state.get('job_id')!=job or state.get('status')!='completed' or state.get('exit_code')!=0:
        raise ValueError('job did not complete successfully')
    return state,json.loads(state['stdout_tail'].strip().splitlines()[-1])


def register(projection_job, browser_job, expected_previous, sample_folder, sample_batch):
    if not HEX.fullmatch(expected_previous or '') or not isinstance(sample_folder,str) or not 1<=len(sample_folder)<=200 or type(sample_batch) is not int or not 0<=sample_batch<=100000:
        raise ValueError('invalid expected registration or sample')
    projection,pr=completed(projection_job); browser,br=completed(browser_job)
    pc=projection.get('command');bc=browser.get('command')
    if (not isinstance(pc,list) or len(pc)!=14 or pc[0:2]!=['python3',BASE+'repository-projection-full-629f8620714b.pyz'] or pc[-2]!='--output' or not isinstance(pc[-1],str) or not pc[-1].startswith(BASE)):
        raise ValueError('projection command mismatch')
    source=pc[-1][len(BASE):]
    if not PROJECTION.fullmatch(source) or not HEX.fullmatch(pr.get('archive_sha256','')) or pr.get('coverage')!='filtered_repository_membership_not_full_corpus':
        raise ValueError('invalid projection receipt')
    if (not isinstance(bc,list) or len(bc)!=8 or bc[:2]!=['python3',BASE+'repository-browser-builder-15f3a9da.pyz'] or
            bc[2:6]!=['--source',BASE+source,'--source-sha256',pr['archive_sha256']] or bc[6]!='--output' or not isinstance(bc[7],str) or not bc[7].startswith(BASE)):
        raise ValueError('browser command mismatch')
    index=bc[7][len(BASE):]
    counts=pr.get('counts',{})
    if (not INDEX.fullmatch(index) or not HEX.fullmatch(br.get('sha256','')) or br.get('format')!='repository-browser-v1' or
            br.get('projection_sha256')!=pr['archive_sha256'] or br.get('files')!=counts.get('repository_file_nodes') or br.get('folders')!=counts.get('repository_hubs')):
        raise ValueError('browser receipt mismatch')
    # Every interpolated path component is either fixed or matched above.
    ps=f"""$ErrorActionPreference='Stop';$c='{CHECKER}';if((Get-FileHash $c -Algorithm SHA256).Hash.ToLower() -ne '{CHECKER_HASH}'){{throw 'checker'}};$d='{WINDOWS}';$out=@();foreach($n in @('repository-projection-full-629f8620714b.pyz','repository-browser-builder-15f3a9da.pyz','repository-browser-query-cac083e2e7b2.pyz','{source}','{index}')){{$x=Join-Path $d $n;if(-not ((& $c -Path $x|ConvertFrom-Json).private_allowlist_pass)){{throw 'private ACL'}};$out+=@{{name=$n;sha256=(Get-FileHash $x -Algorithm SHA256).Hash.ToLower()}}}};@{{files=$out}}|ConvertTo-Json -Depth 5 -Compress"""
    checked=powershell(ps)
    if {x['name']:x['sha256'] for x in checked.get('files',[])}!={
        'repository-projection-full-629f8620714b.pyz':PROJECTOR,'repository-browser-builder-15f3a9da.pyz':BUILDER,
        'repository-browser-query-cac083e2e7b2.pyz':QUERY,source:pr['archive_sha256'],index:br['sha256']}:
        raise ValueError('artifact hash mismatch')
    folder=hashlib.sha256(sample_folder.encode()).hexdigest()[:16]
    ps_query=f"$ErrorActionPreference='Stop';$q='{WINDOWS}\\repository-browser-query-cac083e2e7b2.pyz';if((Get-FileHash $q -Algorithm SHA256).Hash.ToLower() -ne '{QUERY}'){{throw 'query pin'}};$v=[Console]::In.ReadToEnd();$v | & 'C:\\Users\\Isaia\\AppData\\Local\\Programs\\Python\\Python311\\python.exe' $q;exit $LASTEXITCODE"
    sample=powershell(ps_query,json.dumps({'sha256':br['sha256'],'index':index,'folder':folder,'offset':0,'limit':1,'scope':'all'}))
    if (sample.get('folder_id')!=folder or sample.get('name')!=sample_folder or sample.get('projection_sha256')!=pr['archive_sha256'] or
            sample.get('untrusted_source_text') is not True or not sample.get('files') or sample['files'][0].get('batch')!=sample_batch):
        raise ValueError('independent folder query failed')
    root=Path.home()/'Library/Application Support/SecondBrainBridge/orion-snapshots';private_dir(root.parent);private_dir(root)
    target=root/'repository-browser-remote.json';lock_path=root/'.repository-browser-registration.lock'
    fd=os.open(lock_path,os.O_CREAT|os.O_RDWR|getattr(os,'O_NOFOLLOW',0),0o600)
    with os.fdopen(fd,'r+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        info=target.lstat()
        if target.is_symlink() or not target.is_file() or info.st_uid!=os.getuid() or info.st_mode&0o077:raise ValueError('unsafe prior registration')
        old=target.read_bytes();current=json.loads(old)
        record={'format':'repository-browser-v1','sha256':br['sha256'],'projection_sha256':pr['archive_sha256'],
                'files':br['files'],'folders':br['folders'],'job_id':browser_job,'index':index}
        if current==record:return {'registered':True,'already_present':True,'files':br['files'],'folders':br['folders']}
        if current.get('sha256')!=expected_previous:raise ValueError('previous registration changed')
        backup=root/('repository-browser-backup-'+hashlib.sha256(old).hexdigest()+'.json')
        try:os.link(target,backup)
        except FileExistsError:
            if backup.is_symlink() or backup.read_bytes()!=old:raise ValueError('backup differs')
        fd,tmp=tempfile.mkstemp(prefix='.browser-registration-',dir=root)
        try:
            with os.fdopen(fd,'w') as f:json.dump(record,f);f.flush();os.fsync(f.fileno())
            now=target.lstat()
            if (now.st_ino,now.st_dev)!=(info.st_ino,info.st_dev) or target.read_bytes()!=old:raise ValueError('registration changed during verification')
            os.replace(tmp,target)
        finally:Path(tmp).unlink(missing_ok=True)
    return {'registered':True,'already_present':False,'files':br['files'],'folders':br['folders'],'sample_folder':folder}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--projection-job',required=True);p.add_argument('--browser-job',required=True)
    p.add_argument('--expected-previous',required=True);p.add_argument('--sample-folder',required=True);p.add_argument('--sample-batch',type=int,required=True)
    a=p.parse_args();print(json.dumps(register(a.projection_job,a.browser_job,a.expected_previous,a.sample_folder,a.sample_batch)))
