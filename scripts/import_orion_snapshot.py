#!/usr/bin/env python3
"""Import one successful Orion research-index artifact to the private Mac cache."""
from __future__ import annotations
import argparse,base64,datetime,fcntl,hashlib,json,os,re,sqlite3,stat,subprocess,tempfile
from pathlib import Path
from urllib.request import Request,urlopen

HOME=Path.home();BASE=HOME/'Library/Application Support/SecondBrainBridge';ROOT=BASE/'orion-snapshots'
JOB=re.compile(r'wrk_[a-f0-9]{32}\Z'); HEX=re.compile(r'[a-f0-9]{64}\Z'); INLINE_LIMIT=8*1024*1024; LIMIT=64*1024*1024

def fetch_large_snapshot(job_id:str, expected:dict)->bytes:
    """Fetch a manifest-bound private Orion artifact through authenticated SFTP."""
    if not JOB.fullmatch(job_id) or expected.get('name')!='knowledge.sqlite' or not HEX.fullmatch(expected.get('sha256','')) or not INLINE_LIMIT<expected.get('bytes',0)<=LIMIT:
        raise ValueError('invalid large artifact manifest')
    fd,name=tempfile.mkstemp(prefix='.fetch-',dir=ROOT);os.close(fd);path=Path(name)
    try:
        remote=f'/C:/Users/Isaia/AppData/Local/SecondBrainOrion/private/jobs/{job_id}/out/knowledge.sqlite'
        batch=f'get "{remote}" "{path}"\n'
        result=subprocess.run(['sftp','-o','BatchMode=yes','-o','ConnectTimeout=10','-b','-','orion'],input=batch.encode(),capture_output=True,timeout=180)
        if result.returncode:raise RuntimeError('private Orion snapshot transfer failed')
        info=path.lstat()
        if not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077 or info.st_size!=expected['bytes']:
            raise ValueError('unsafe or incomplete transferred snapshot')
        data=path.read_bytes()
        if hashlib.sha256(data).hexdigest()!=expected['sha256']:raise ValueError('transferred snapshot hash mismatch')
        return data
    finally:path.unlink(missing_ok=True)

def private_dir(p:Path):
    st=p.lstat()
    if not stat.S_ISDIR(st.st_mode) or stat.S_ISLNK(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:raise ValueError('unsafe private directory')

def call(topic:str,params:dict)->dict:
    token=(HOME/'.orion-control/token').read_text().strip()
    if not token or '\n' in token or '\r' in token:raise ValueError('invalid local control token')
    request=Request('http://127.0.0.1:8788/api/services/orion/'+topic,data=json.dumps({'params':params}).encode(),headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'},method='POST')
    with urlopen(request,timeout=60) as response:raw=response.read(13*1024*1024+1)
    if len(raw)>13*1024*1024:raise ValueError('response exceeds limit')
    result=json.loads(raw)
    if result.get('ok') is not True:raise RuntimeError('Orion request failed')
    return result['result']

def index_metadata(path:Path,source_id:str)->dict:
    db=sqlite3.connect(f'file:{path}?mode=ro',uri=True)
    try:
        if db.execute('PRAGMA quick_check').fetchone()[0]!='ok':raise ValueError('index integrity check failed')
        meta=dict(db.execute('SELECT key,value FROM metadata'))
        count=db.execute('SELECT count(*) FROM notes').fetchone()[0]
        if meta.get('format')!='orion-fts-v1' or meta.get('source_id')!=source_id or not HEX.fullmatch(meta.get('manifest_sha256','')) or not meta.get('indexed_at') or int(meta['note_count'])!=count:raise ValueError('index metadata mismatch')
        lossy=int(meta['lossy_notes']);actual=db.execute("SELECT count(*) FROM notes WHERE encoding='utf8_replacement'").fetchone()[0]
        if lossy!=actual:raise ValueError('index encoding metadata mismatch')
        datetime.datetime.fromisoformat(meta['indexed_at'].replace('Z','+00:00'))
        return meta
    finally:db.close()

def import_snapshot(job_id:str, registry_hash:str, builder_hash:str, source_id:str='research')->dict:
    if source_id not in ('research','chatgpt-archive','book-knowledge','claude-code-orion','claude-code-mac') or not JOB.fullmatch(job_id) or not HEX.fullmatch(registry_hash) or not HEX.fullmatch(builder_hash):raise ValueError('invalid source, job or pin')
    private_dir(BASE);ROOT.mkdir(mode=0o700,exist_ok=True);private_dir(ROOT)
    state=call('workers.status',{'job_id':job_id,'log_limit':0});p=state.get('params',{})
    if state.get('status')!='succeeded' or state.get('job_type')!='knowledge.vault_index' or p.get('vault_id')!=source_id or p.get('registry_sha256')!=registry_hash or p.get('builder_sha256')!=builder_hash:raise ValueError('job identity, status or pins do not match')
    expected=next((x for x in state.get('artifacts',[]) if x.get('name')=='knowledge.sqlite'),None)
    if not expected or not HEX.fullmatch(expected.get('sha256','')) or not 0<expected.get('bytes',0)<=LIMIT:raise ValueError('invalid or oversized artifact manifest')
    if expected['bytes']>INLINE_LIMIT:
        data=fetch_large_snapshot(job_id,expected);transport='authenticated_orion_sftp'
    else:
        response=call('workers.artifacts',{'job_id':job_id,'fetch':'knowledge.sqlite'});fetch=response.get('fetch',{})
        data=base64.b64decode(fetch.get('base64',''),validate=True)
        if response.get('status')!='succeeded' or fetch.get('name')!='knowledge.sqlite' or fetch.get('sha256')!=expected['sha256']:raise ValueError('artifact fetch mismatch')
        transport='authenticated_orion_worker'
    digest=hashlib.sha256(data).hexdigest()
    if expected['sha256']!=digest or expected['bytes']!=len(data):raise ValueError('artifact hash or length mismatch')
    session_counts=None
    if source_id=='claude-code-mac':
        evidence=next((x for x in state.get('artifacts',[]) if x.get('name')=='claude-coverage.json'),None)
        if not evidence or not HEX.fullmatch(evidence.get('sha256','')) or not 0<evidence.get('bytes',0)<=65536:raise ValueError('invalid Claude coverage artifact')
        raw_fetch=call('workers.artifacts',{'job_id':job_id,'fetch':'claude-coverage.json'}).get('fetch',{})
        raw=base64.b64decode(raw_fetch.get('base64',''),validate=True)
        if raw_fetch.get('name')!='claude-coverage.json' or hashlib.sha256(raw).hexdigest()!=evidence['sha256'] or raw_fetch.get('sha256')!=evidence['sha256'] or len(raw)!=evidence['bytes']:raise ValueError('Claude coverage artifact mismatch')
        coverage_report=json.loads(raw);session_counts=coverage_report.get('counts')
        keys=('discovered','indexed','messages','skipped','skipped_links','parts','nul_replacements')
        if coverage_report.get('source_id')!=source_id or coverage_report.get('hosted_claude_chats') is not False or not isinstance(session_counts,dict) or any(type(session_counts.get(k)) is not int or session_counts[k]<0 for k in keys) or session_counts['indexed']+session_counts['skipped']!=session_counts['discovered']:raise ValueError('Claude coverage report invalid')
    lock=ROOT/'.import.lock'
    fd=os.open(lock,os.O_CREAT|os.O_RDWR|getattr(os,'O_NOFOLLOW',0),0o600)
    with os.fdopen(fd,'r+') as guard:
        fcntl.flock(guard,fcntl.LOCK_EX)
        fd,tmp_name=tempfile.mkstemp(prefix='.index-',dir=ROOT);tmp=Path(tmp_name)
        try:
            with os.fdopen(fd,'wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
            meta=index_metadata(tmp,source_id)
            if session_counts is not None and session_counts['parts']!=int(meta['note_count']):raise ValueError('Claude coverage part count mismatch')
            current=ROOT/(source_id+'-current.json')
            if current.exists():
                info=current.lstat()
                if not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode&0o077:raise ValueError('unsafe current manifest')
                previous=json.loads(current.read_text())
                old=ROOT/previous['file']
                if previous['file']!=f"{source_id}-{previous['sha256']}.sqlite" or not HEX.fullmatch(previous['sha256']):raise ValueError('unsafe previous manifest')
                if old.exists():
                    old_stat=old.lstat()
                    if not stat.S_ISREG(old_stat.st_mode) or stat.S_ISLNK(old_stat.st_mode) or old_stat.st_uid!=os.getuid() or old_stat.st_mode&0o077:raise ValueError('unsafe prior snapshot')
                    old_meta=index_metadata(old,source_id)
                    if datetime.datetime.fromisoformat(old_meta['indexed_at'].replace('Z','+00:00'))>datetime.datetime.fromisoformat(meta['indexed_at'].replace('Z','+00:00')):raise ValueError('refusing to replace a newer snapshot')
            target=ROOT/f'{source_id}-{digest}.sqlite'
            try:os.link(tmp,target)
            except FileExistsError:
                st=target.lstat()
                if not stat.S_ISREG(st.st_mode) or stat.S_ISLNK(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or hashlib.sha256(target.read_bytes()).hexdigest()!=digest:raise ValueError('existing snapshot mismatch')
            coverage={'research':'registered_staged_markdown_and_text','chatgpt-archive':'partial_archive_visible_messages_all_branches','book-knowledge':'selected_book_and_technique_markdown_summaries','claude-code-orion':'orion_local_claude_code_text_only_not_hosted_chats','claude-code-mac':'mac_staged_sessions_only_not_hosted_chats'}
            record={'source_id':source_id,'file':target.name,'sha256':digest,'source_coverage':coverage[source_id],'transport':transport,'note_count':int(meta['note_count']),'lossy_notes':int(meta['lossy_notes']),'job_id':job_id,'registry_sha256':registry_hash,'builder_sha256':builder_hash,'indexed_at':meta['indexed_at']}
            if session_counts is not None:record['session_counts']=session_counts
            outfd,outname=tempfile.mkstemp(prefix='.manifest-',dir=ROOT);out=Path(outname)
            try:
                with os.fdopen(outfd,'w') as f:json.dump(record,f);f.flush();os.fsync(f.fileno())
                os.replace(out,current)
            finally:out.unlink(missing_ok=True)
            return {'job_id':job_id,'sha256':digest,'notes':record['note_count'],'lossy_notes':record['lossy_notes'],'indexed_at':meta['indexed_at'],'imported':True}
        finally:tmp.unlink(missing_ok=True)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source',choices=('research','chatgpt-archive','book-knowledge','claude-code-orion','claude-code-mac'),default='research');p.add_argument('--job-id',required=True);p.add_argument('--registry-sha256',required=True);p.add_argument('--builder-sha256',required=True);a=p.parse_args();print(json.dumps(import_snapshot(a.job_id,a.registry_sha256,a.builder_sha256,a.source)))
