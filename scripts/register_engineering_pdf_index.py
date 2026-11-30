#!/usr/bin/env python3
"""Verify and import the selected Orion PDF-page index into private search."""
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile

from import_orion_snapshot import BASE as LOCAL_BASE, ROOT, call, index_metadata, private_dir
from register_orion_repository_batch import BASE, WINDOWS, CHECKER, CHECKER_HASH, BUILDER_HASH, powershell

EXTRACT_JOB = 'job_ee6859e2c0864ee9ae4e36b82b1f492e'
INDEX_JOB = 'job_8a43f9696163468a8d3b9fbe9a731995'
MANIFEST = '8951afc20c8bfd502fd2485d17d371342834083f60b7c8721d92c677c3037306'
EXTRACTOR = '46e0e6ffa2ef11b646eec996d4f964b1c28e145a095343d6f78f7b2eddcb7303'
WRAPPER = 'dd257a3207f42d2b6d011d00323b10de1fff7bedb5e4e32fb0f26e332444fb65'
SOURCE = 'engineering-pdf-pages'


def register():
    remote = BASE+'engineering-pdfs-20261130-v1/'
    e = call('agents.status', {'job_id': EXTRACT_JOB})
    expected_e = ['python3',remote+'run_native_pdf_extract.py','--extractor',remote+'extract_pdf_pages.py',
                  '--extractor-sha256',EXTRACTOR,'--manifest',remote+'manifest.json','--manifest-sha256',MANIFEST,
                  '--source',remote+'sources','--output',remote+'extracted']
    if e.get('status') != 'completed' or e.get('exit_code') != 0 or e.get('command') != expected_e:
        raise ValueError('unverified extraction job')
    coverage = json.loads(e['stdout_tail'].strip().splitlines()[-1])
    if (coverage.get('manifest_sha256') != MANIFEST or
            coverage.get('coverage') != 'selected_pdf_pages_text_only_no_ocr' or
            coverage.get('counts') != {'documents':6,'pages':27,'text_pages':27,'empty_pages':0,'failed_pages':0,'failed_documents':0}):
        raise ValueError('unexpected extraction coverage')
    i = call('agents.status', {'job_id': INDEX_JOB})
    expected_i = ['python3', BASE+'repository-build-index-v1.py','--source',remote+'extracted/notes',
                  '--output',remote+'index/knowledge.sqlite','--source-id',SOURCE]
    if i.get('status') != 'completed' or i.get('exit_code') != 0 or i.get('command') != expected_i:
        raise ValueError('unverified index job')
    receipt = json.loads(i['stdout_tail'].strip().splitlines()[-1])
    if receipt.get('source_id') != SOURCE or receipt.get('note_count') != '27' or receipt.get('lossy_notes') != '0':
        raise ValueError('index coverage mismatch')
    ps = f"""$ErrorActionPreference='Stop';$c='{CHECKER}';if((Get-FileHash $c -Algorithm SHA256).Hash.ToLower() -ne '{CHECKER_HASH}'){{throw 'checker'}};$d='{WINDOWS}';$root=Join-Path $d 'engineering-pdfs-20261130-v1';if(-not ((& $c -Path $root -Recurse|ConvertFrom-Json).private_allowlist_pass)){{throw 'ACL'}};$checks=@{{'manifest.json'='{MANIFEST}';'extract_pdf_pages.py'='{EXTRACTOR}';'run_native_pdf_extract.py'='{WRAPPER}'}};foreach($n in $checks.Keys){{if((Get-FileHash (Join-Path $root $n) -Algorithm SHA256).Hash.ToLower() -ne $checks[$n]){{throw 'input pin'}}}};if((Get-FileHash (Join-Path $d 'repository-build-index-v1.py') -Algorithm SHA256).Hash.ToLower() -ne '{BUILDER_HASH}'){{throw 'builder pin'}};$p=Join-Path $root 'index\\knowledge.sqlite';[pscustomobject]@{{private=$true;sha256=(Get-FileHash $p -Algorithm SHA256).Hash.ToLower();bytes=(Get-Item $p).Length}}|ConvertTo-Json -Compress"""
    artifact = powershell(ps)
    if artifact.get('private') is not True or not 0 < artifact.get('bytes',0) <= 64*1024*1024:
        raise ValueError('unsafe artifact')
    private_dir(LOCAL_BASE); private_dir(ROOT)
    manifest_path = ROOT/('engineering-pdfs-'+MANIFEST+'.json')
    if manifest_path.is_symlink() or hashlib.sha256(manifest_path.read_bytes()).hexdigest() != MANIFEST:
        raise ValueError('local source manifest mismatch')
    docs = {d['sha256']:d for d in json.loads(manifest_path.read_text())['documents']}
    fd, name = tempfile.mkstemp(prefix='.pdf-index-', dir=ROOT); os.close(fd)
    temporary = Path(name)
    try:
        source = '/C:/Users/Isaia/AppData/Local/SecondBrainOrion/private/claude-indexing-20261127/engineering-pdfs-20261130-v1/index/knowledge.sqlite'
        result = subprocess.run(['sftp','-o','BatchMode=yes','-o','ConnectTimeout=10','-b','-','orion'],
                                input=f'get "{source}" "{temporary}"\n'.encode(),capture_output=True,timeout=120)
        if result.returncode:
            raise RuntimeError('index transfer failed')
        raw = temporary.read_bytes()
        if len(raw) != artifact['bytes'] or hashlib.sha256(raw).hexdigest() != artifact['sha256']:
            raise ValueError('transferred artifact mismatch')
        meta = index_metadata(temporary, SOURCE)
        if meta['note_count'] != '27' or meta['manifest_sha256'] != receipt['manifest_sha256']:
            raise ValueError('index metadata mismatch')
        db = sqlite3.connect(f'file:{temporary}?mode=ro', uri=True)
        try:
            rows = db.execute('SELECT rel,text FROM notes ORDER BY rel').fetchall()
            for rel, text in rows:
                line = next((x for x in text.splitlines() if x.startswith('Metadata: ')), '')
                if not line.startswith('Metadata: '+chr(96)) or not line.endswith(chr(96)):
                    raise ValueError('missing page metadata')
                page = json.loads(line[len('Metadata: ')+1:-1])
                doc = docs.get(page.get('source_sha256'))
                n = page.get('page')
                if (not doc or page.get('source_original_path') != doc['original_path'] or type(n) is not int or
                        n < 1 or n > page.get('document_pages',0) or
                        rel != doc['sha256']+'-p'+str(n).zfill(4)+'.md' or
                        page.get('extraction_status') != 'text_extracted'):
                    raise ValueError('page provenance mismatch')
        finally:
            db.close()
        target = ROOT/f"{SOURCE}-{artifact['sha256']}.sqlite"
        try:
            os.link(temporary,target)
        except FileExistsError:
            if target.is_symlink() or hashlib.sha256(target.read_bytes()).hexdigest() != artifact['sha256']:
                raise ValueError('existing index mismatch')
        record = {'source_id':SOURCE,'file':target.name,'sha256':artifact['sha256'],'note_count':27,
                  'lossy_notes':0,'indexed_at':meta['indexed_at'],'job_id':INDEX_JOB,
                  'extract_job_id':EXTRACT_JOB,'manifest_sha256':MANIFEST,
                  'coverage':'selected_pdf_pages_text_only_no_ocr','documents':6}
        current = ROOT/(SOURCE+'-current.json')
        fd, name = tempfile.mkstemp(prefix='.pdf-manifest-',dir=ROOT)
        try:
            with os.fdopen(fd,'w') as f:
                json.dump(record,f);f.flush();os.fsync(f.fileno())
            try: os.link(name,current)
            except FileExistsError:
                if current.is_symlink() or json.loads(current.read_text()) != record:
                    raise ValueError('different PDF index already registered')
        finally: Path(name).unlink(missing_ok=True)
        return {'registered':True,'pages':27,'documents':6,'sha256':artifact['sha256']}
    finally:
        temporary.unlink(missing_ok=True)


if __name__ == '__main__':
    print(json.dumps(register()))
