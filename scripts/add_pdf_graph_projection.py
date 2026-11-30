#!/usr/bin/env python3
"""Add source-verified PDF document and page nodes to an overview vault.

The nodes contain metadata and links, not extracted document text. The
source index and original overview archive remain authoritative snapshots.
"""
import argparse
import fcntl
import hashlib
import html
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import tarfile
import tempfile

HEX = re.compile(r'[a-f0-9]{64}\Z')
PREFIX = 'Second Brain Projection/Engineering PDFs'
MARKER = '\n## Engineering PDFs\n\n- [[Second Brain Projection/Engineering PDFs/Engineering PDFs|Engineering PDFs]]\n'


def read_private(path: Path, max_bytes: int) -> bytes:
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077 or st.st_size > max_bytes:
        raise ValueError('unsafe private input')
    data = path.read_bytes()
    after = path.lstat()
    if len(data) != st.st_size or (st.st_dev, st.st_ino, st.st_mtime_ns, st.st_size) != (after.st_dev, after.st_ino, after.st_mtime_ns, after.st_size):
        raise ValueError('input changed')
    return data


def display(value: str) -> str:
    return html.escape(value.replace('\n', ' ').replace('\r', ' ')).replace('[', '&#91;').replace(']', '&#93;').replace('|', '&#124;').replace(chr(96), '&#96;')


def graph_files(docs: dict, groups: dict, readable: bool) -> dict:
    files={}
    collection=['# Engineering PDFs','','Selected dated PDF text snapshots; links reflect source-document page membership, not inferred concepts.','',
                '[[Second Brain Projection]]','']
    for digest,pages in sorted(groups.items(),key=lambda item:docs[item[0]]['original_path'].casefold()):
        doc=docs[digest]; name=display(Path(doc['original_path']).name)
        label=re.sub(r'\s+', ' ', re.sub(r'[^A-Za-z0-9 _-]', ' ', Path(doc['original_path']).stem)).strip()[:56].strip() or 'Document'
        doc_name=f'{label} {digest[:12]}' if readable else f'Document {digest}'
        doc_target=f'{PREFIX}/Documents/{doc_name}'
        collection.append(f'- [[{doc_target}|{name}]]')
        body=[f'# {name}','','Selected source PDF; page links reflect the document itself.','',
              f'Source path: {display(doc["original_path"])}',f'Source SHA-256: {digest}','',
              f'[[{PREFIX}/Engineering PDFs|Engineering PDFs]]','']
        for page in sorted(pages,key=lambda x:x['page']):
            n=page['page'];page_id=digest+'-p'+str(n).zfill(4)
            page_name=f'{label} page {n:04d} {digest[:12]}' if readable else f'PDF {page_id}'
            target=f'{PREFIX}/Pages/{page_name}'
            body.append(f'- [[{target}|Page {n}]]')
            path=f'Pages/{page_name}.md'
            if path in files:raise ValueError('duplicate page note name')
            files[path]=(
                f'# {name} — page {n}\n\nPage {n} of {page["document_pages"]}. '
                f'Extraction status: {display(page["extraction_status"])}; no OCR.\n\n'
                f'Source SHA-256: {digest}\n\n[[{doc_target}|Source document]]\n\n'
                f'[Read extracted page](http://127.0.0.1:8842/?pdf={page_id})\n').encode()
        path=f'Documents/{doc_name}.md'
        if path in files:raise ValueError('duplicate document note name')
        files[path]=('\n'.join(body)+'\n').encode()
    files['Engineering PDFs.md']=('\n'.join(collection)+'\n').encode()
    return files


def existing_graph(target: Path) -> dict:
    if target.is_symlink() or not target.is_dir():
        raise ValueError('existing PDF graph differs')
    existing={}
    for root, directories, names in os.walk(target, followlinks=False):
        if any((Path(root)/name).is_symlink() for name in directories + names):
            raise ValueError('unexpected symlink in PDF graph')
        for name in names:
            path=Path(root)/name
            if not path.is_file():
                raise ValueError('unexpected entry in PDF graph')
            existing[path.relative_to(target).as_posix()]=path.read_bytes()
    return existing


def build(registration: Path, source_manifest: Path, archive: Path, archive_sha256: str, vault: Path, apply: bool) -> dict:
    if not HEX.fullmatch(archive_sha256 or '') or not vault.is_absolute() or vault.is_symlink() or not vault.is_dir():
        raise ValueError('invalid vault or archive pin')
    if vault.stat().st_uid != os.getuid() or vault.stat().st_mode & 0o077:
        raise ValueError('vault must be private')
    reg = json.loads(read_private(registration, 8192))
    if reg.get('source_id') != 'engineering-pdf-pages' or not HEX.fullmatch(reg.get('sha256','')) or reg.get('file') != 'engineering-pdf-pages-'+reg['sha256']+'.sqlite':
        raise ValueError('invalid PDF snapshot registration')
    snapshot = registration.parent/reg['file']
    index_data = read_private(snapshot, 64*1024*1024)
    if hashlib.sha256(index_data).hexdigest() != reg['sha256']:
        raise ValueError('PDF index hash mismatch')
    raw_manifest = read_private(source_manifest,256*1024)
    if hashlib.sha256(raw_manifest).hexdigest() != reg.get('manifest_sha256'):
        raise ValueError('PDF source manifest hash mismatch')
    manifest = json.loads(raw_manifest)
    if manifest.get('format') != 'engineering-pdf-manifest-v1':
        raise ValueError('invalid source manifest')
    docs = {x['sha256']:x for x in manifest['documents']}
    if len(docs) != len(manifest['documents']) or len(docs) != reg.get('documents'):
        raise ValueError('document count mismatch')
    if any(not HEX.fullmatch(key or '') or not isinstance(doc.get('original_path'), str) or not doc['original_path'].startswith('/') for key, doc in docs.items()):
        raise ValueError('invalid document identity')
    if hashlib.sha256(read_private(archive,64*1024*1024)).hexdigest() != archive_sha256:
        raise ValueError('overview archive hash mismatch')
    with tarfile.open(archive,'r:gz') as tf:
        members = [m for m in tf if m.name == 'Second Brain Projection.md']
        if len(members) != 1 or not members[0].isfile() or members[0].size > 1024*1024:
            raise ValueError('invalid original overview hub')
        original = tf.extractfile(members[0]).read()
    hub = vault/'Second Brain Projection.md'
    if hub.is_symlink() or not hub.is_file():
        raise ValueError('invalid overview hub')
    groups = {key:[] for key in docs}
    db = sqlite3.connect(snapshot.as_uri()+'?mode=ro',uri=True)
    try:
        db.execute('PRAGMA query_only=ON');db.execute('PRAGMA trusted_schema=OFF')
        if db.execute('PRAGMA quick_check').fetchone() != ('ok',):
            raise ValueError('PDF index integrity')
        metadata = dict(db.execute('SELECT key,value FROM metadata'))
        if metadata.get('source_id') != 'engineering-pdf-pages' or int(metadata.get('note_count','-1')) != reg.get('note_count'):
            raise ValueError('PDF index metadata mismatch')
        for rel,text in db.execute('SELECT rel,text FROM notes ORDER BY rel'):
            line = next((x for x in text.splitlines() if x.startswith('Metadata: ')), '')
            if not line.startswith('Metadata: '+chr(96)) or not line.endswith(chr(96)):
                raise ValueError('missing page provenance')
            page=json.loads(line[len('Metadata: ')+1:-1]); digest=page.get('source_sha256'); n=page.get('page')
            doc=docs.get(digest)
            if (not doc or not HEX.fullmatch(digest or '') or page.get('source_original_path') != doc['original_path'] or
                    type(n) is not int or n < 1 or n > page.get('document_pages',0) or page['document_pages'] > 500 or
                    rel != digest+'-p'+str(n).zfill(4)+'.md' or page.get('source_type') != 'pdf_page' or
                    page.get('coverage') != 'pdf_text_extraction_no_ocr' or page.get('extraction_status') not in ('text_extracted', 'empty_or_image_only', 'extraction_failed')):
                raise ValueError('page identity mismatch')
            groups[digest].append(page)
    finally:
        db.close()
    if sum(map(len,groups.values())) != reg['note_count'] or any(not pages for pages in groups.values()):
        raise ValueError('incomplete page inventory')
    for pages in groups.values():
        count = pages[0]['document_pages']
        if any(page['document_pages'] != count for page in pages) or sorted(page['page'] for page in pages) != list(range(1, count + 1)):
            raise ValueError('incomplete document page sequence')
    files=graph_files(docs,groups,True)
    legacy_files=graph_files(docs,groups,False)
    expected_hub=original+MARKER.encode()
    target=vault/PREFIX
    upgrading=False
    if target.exists():
        existing=existing_graph(target)
        if existing not in (files, legacy_files):
            raise ValueError('existing PDF graph differs')
        if hub.read_bytes() != expected_hub:
            raise ValueError('PDF nodes exist but overview hub differs; inspect before recovery')
        if existing == files:
            return {'documents':len(groups),'pages':reg['note_count'],'already_present':True,'applied':True}
        upgrading=True
    elif hub.read_bytes()!=original:
        raise ValueError('overview hub changed since its archive')
    if not apply:
        return {'documents':len(groups),'pages':reg['note_count'],'already_present':False,'upgrade':upgrading,'applied':False}
    parent=target.parent
    if parent.is_symlink() or not parent.is_dir():
        raise ValueError('invalid graph parent')
    lock_path=vault/'.obsidian'/'pdf-graph-update.lock'
    fd=os.open(lock_path,os.O_CREAT|os.O_RDWR|getattr(os,'O_NOFOLLOW',0),0o600)
    with os.fdopen(fd,'r+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        if upgrading:
            if existing_graph(target)!=legacy_files or hub.read_bytes()!=expected_hub:
                raise ValueError('vault changed before upgrade')
        elif target.exists() or hub.read_bytes()!=original:
            raise ValueError('vault changed before update')
        stage=Path(tempfile.mkdtemp(prefix='.pdf-graph-',dir=parent))
        try:
            for name,data in files.items():
                path=stage/name;path.parent.mkdir(parents=True,exist_ok=True)
                with path.open('xb') as f:f.write(data)
            if upgrading:
                backup_parent=vault.parent
                st=backup_parent.lstat()
                if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:
                    raise ValueError('unsafe backup parent')
                backup=Path(tempfile.mkdtemp(prefix='.engineering-pdf-graph-backup-',dir=backup_parent))
                backup.rmdir()
                os.rename(target,backup)
                try:os.rename(stage,target)
                except BaseException:
                    os.rename(backup,target)
                    raise
                return {'documents':len(groups),'pages':reg['note_count'],'already_present':False,'upgraded':True,'backup':str(backup),'applied':True}
            os.rename(stage,target)
            fd,temp=tempfile.mkstemp(prefix='.projection-hub-',dir=hub.parent)
            try:
                with os.fdopen(fd,'wb') as f:f.write(expected_hub);f.flush();os.fsync(f.fileno())
                if hub.read_bytes()!=original:
                    raise ValueError('overview hub changed before update')
                os.replace(temp,hub)
            finally:Path(temp).unlink(missing_ok=True)
        finally:
            if stage.exists():shutil.rmtree(stage)
    return {'documents':len(groups),'pages':reg['note_count'],'already_present':False,'applied':True}


if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--registration',type=Path,required=True);p.add_argument('--source-manifest',type=Path,required=True)
    p.add_argument('--archive',type=Path,required=True);p.add_argument('--archive-sha256',required=True)
    p.add_argument('--vault',type=Path,required=True);p.add_argument('--apply',action='store_true')
    a=p.parse_args()
    print(json.dumps(build(a.registration,a.source_manifest,a.archive,a.archive_sha256,a.vault,a.apply)))
