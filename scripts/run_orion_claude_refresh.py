#!/usr/bin/env python3
"""Index checked Claude Code staging on Orion and register a verified snapshot."""
import base64,datetime,fcntl,hashlib,json,os,queue,re,secrets,shutil,sqlite3,stat,subprocess,sys,tempfile,threading,uuid
from pathlib import Path
from isolated_memory_refresh_check import ps
from import_orion_snapshot import index_metadata,private_dir

def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()

def current(path):
    s=path.lstat()
    if not stat.S_ISREG(s.st_mode) or path.is_symlink() or s.st_uid!=os.getuid() or s.st_mode&0o077 or s.st_size>16384:raise ValueError('unsafe snapshot registration')
    r=json.loads(path.read_text())
    if r.get('source_id')!='claude-code-mac' or not re.fullmatch(r'[a-f0-9]{64}',r.get('sha256','')) or r.get('file')!='claude-code-mac-'+r['sha256']+'.sqlite':raise ValueError('invalid snapshot registration')
    return r

def check_snapshot(repo,index,sample):
    client="""import {readClaudeCodeSnapshot} from './agent/orion-fts.mjs';
const p=await readClaudeCodeSnapshot(process.env.INDEX,process.env.SAMPLE,0,200,'claude-code-mac');
if(p.session_id!==process.env.SAMPLE||p.source.machine!=='mac')throw Error('snapshot read mismatch');
console.log(JSON.stringify({read:true,source:p.evidence}));"""
    env=os.environ.copy();env.update({'INDEX':str(index),'SAMPLE':sample})
    check=subprocess.run(['node','--input-type=module','-e',client],cwd=repo,env=env,capture_output=True,text=True,timeout=30)
    if check.returncode:raise RuntimeError('snapshot client check failed: '+check.stderr[-1000:])
    return json.loads(check.stdout)

def install(archive,ready,root,previous,old_root):
    private_dir(root);old=old_root/previous['file'];s=old.lstat()
    if not stat.S_ISREG(s.st_mode) or old.is_symlink() or s.st_uid!=os.getuid() or s.st_mode&0o077 or sha(old)!=previous['sha256']:raise ValueError('old snapshot changed')
    if sha(archive)!=ready['index_sha256'] or archive.stat().st_size!=ready['index_bytes']:raise ValueError('transferred snapshot mismatch')
    meta=index_metadata(archive,'claude-code-mac');counts=ready['coverage']['counts']
    if meta['indexed_at']!=ready['indexed_at'] or int(meta['note_count'])!=counts['parts'] or counts['indexed']+counts['skipped']!=counts['discovered']:raise ValueError('snapshot coverage mismatch')
    def names(path):
        db=sqlite3.connect(f'file:{path}?mode=ro',uri=True)
        try:return {r[0] for r in db.execute('SELECT rel FROM notes')}
        finally:db.close()
    if not names(old).issubset(names(archive)):raise ValueError('refusing to drop previously indexed parts')
    if datetime.datetime.fromisoformat(meta['indexed_at'].replace('Z','+00:00'))<=datetime.datetime.fromisoformat(previous['indexed_at'].replace('Z','+00:00')):raise ValueError('new snapshot is not newer')
    record={'source_id':'claude-code-mac','file':'claude-code-mac-'+ready['index_sha256']+'.sqlite','sha256':ready['index_sha256'],'source_coverage':'mac_staged_sessions_only_not_hosted_chats','transport':'authenticated_orion_sftp','note_count':int(meta['note_count']),'lossy_notes':int(meta['lossy_notes']),'job_id':ready['job_id'],'registry_sha256':ready['registry_sha256'],'builder_sha256':ready['builder_sha256'],'indexed_at':meta['indexed_at'],'session_counts':counts}
    lock=root/'.import.lock';fd=os.open(lock,os.O_CREAT|os.O_RDWR|getattr(os,'O_NOFOLLOW',0),0o600)
    with os.fdopen(fd,'r+') as guard:
        fcntl.flock(guard,fcntl.LOCK_EX);manifest=root/'claude-code-mac-current.json'
        if manifest.exists() and current(manifest)!=previous:raise ValueError('active snapshot changed during refresh')
        if not manifest.exists() and root==old_root:raise ValueError('active registration disappeared')
        target=root/record['file']
        try:os.link(archive,target)
        except FileExistsError:
            s=target.lstat()
            if not stat.S_ISREG(s.st_mode) or target.is_symlink() or s.st_uid!=os.getuid() or s.st_mode&0o077 or sha(target)!=record['sha256']:raise ValueError('existing index differs')
        fd,tmp=tempfile.mkstemp(prefix='.manifest-',dir=root)
        try:
            with os.fdopen(fd,'w') as f:json.dump(record,f);f.flush();os.fsync(f.fileno())
            os.replace(tmp,manifest)
        finally:Path(tmp).unlink(missing_ok=True)
    return record

def main():
    if sys.argv[1:] not in ([],['--fixture']):raise ValueError('only --fixture supported')
    fixture=sys.argv[1:]==['--fixture'];repo=Path(__file__).resolve().parent.parent;app=Path.home()/'Library/Application Support/SecondBrainBridge';parent=app/'orion-snapshots';private_dir(app);private_dir(parent)
    receipt=app/'claude-mac-with-archives-20261204-refresh.json';rs=receipt.lstat()
    if not stat.S_ISREG(rs.st_mode) or receipt.is_symlink() or rs.st_uid!=os.getuid() or rs.st_mode&0o077 or rs.st_size>4*1024*1024:raise ValueError('unsafe staging receipt')
    stage=json.loads(receipt.read_text());remote_root=stage['orion_staging_root'];match=re.fullmatch(r'C:\\Users\\Isaia\\AppData\\Local\\SecondBrainOrion\\private\\claude-indexing-20261127\\(claude-mac-[a-f0-9]{16})',remote_root)
    files=stage['files'];items={x['path']:x['size'] for x in files}
    if not match or stage.get('registered') is not False or stage.get('verification')!='private_acl_and_matching_relative_paths_and_sizes' or len(files)!=stage['file_count'] or len(items)!=len(files) or sum(items.values())!=stage['bytes'] or stage['skipped']:raise ValueError('invalid staging receipt')
    previous=current(parent/'claude-code-mac-current.json');temp=Path(tempfile.mkdtemp(prefix='.claude-refresh-',dir=parent)).resolve();task=uuid.uuid4().hex
    inventory=temp/'inventory.json';inventory.write_text(json.dumps(items,sort_keys=True));inventory.chmod(0o600)
    token=temp/'token';token.write_text(secrets.token_hex(32));token.chmod(0o600);builder=temp/'builder.pyz'
    subprocess.run([sys.executable,str(repo/'orion/prepare_claude_code_builder.py'),'--output',str(builder)],capture_output=True,text=True,timeout=10,check=True)
    runner=repo/'orion/task_claude_refresh.py';bsha=sha(builder);rsha=sha(runner);isha=sha(inventory)
    remote='C:/Users/Isaia/AppData/Local/SecondBrainOrion/private/knowledge-stage-v4/memory-typed-prep-20261204-a';rr=f'{remote}/claude-runner-{task}.py';rb=f'{remote}/claude-builder-{task}.pyz';rt=f'{remote}/claude-token-{task}';ri=f'{remote}/claude-inventory-{task}.json'
    process=None;started=False;terminal=False;ready=None;installed=False;verified=False
    try:
        batch=f'put "{runner}" "/{rr}"\nput "{builder}" "/{rb}"\nput "{token}" "/{rt}"\nput "{inventory}" "/{ri}"\n'
        if subprocess.run(['sftp','-o','BatchMode=yes','-b','-','orion'],input=batch,capture_output=True,text=True,timeout=120).returncode:raise RuntimeError('task upload failed')
        program=f"""$ErrorActionPreference='Stop';$r='{rr}';$b='{rb}';$t='{rt}';$i='{ri}';$c='C:/orion/releases/orion-control-plane-everreach-native-20261127/workers/check_private_acl.ps1';
if((Get-FileHash $c -Algorithm SHA256).Hash.ToLower() -ne '89d3f3eb1fc188b8f0458abf73a9546ba6451e1e24f9de27f091762a5738ff5a' -or (Get-FileHash $r -Algorithm SHA256).Hash.ToLower() -ne '{rsha}' -or (Get-FileHash $b -Algorithm SHA256).Hash.ToLower() -ne '{bsha}' -or (Get-FileHash $i -Algorithm SHA256).Hash.ToLower() -ne '{isha}'){{throw 'task pin'}};
foreach($x in @($r,$b,$t,$i)){{if(-not ((& $c -Path $x|ConvertFrom-Json).private_allowlist_pass)){{throw 'task ACL'}}}};
& 'C:/Users/Isaia/AppData/Local/Programs/Python/Python311/python.exe' $r '{match.group(1)}' $i '{isha}' $b '{bsha}' $t '{'fixture' if fixture else 'live'}';exit $LASTEXITCODE"""
        encoded=base64.b64encode(program.encode('utf-16le')).decode('ascii')
        process=subprocess.Popen(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=5','orion','powershell','-NoProfile','-NonInteractive','-EncodedCommand',encoded],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,bufsize=1);started=True
        lines=queue.Queue();errors=[]
        def read_lines():
            for line in process.stdout:lines.put(line)
            lines.put(None)
        def read_errors():
            for line in process.stderr:errors.append(line[-1000:])
        threading.Thread(target=read_lines,daemon=True).start();threading.Thread(target=read_errors,daemon=True).start()
        while True:
            try:line=lines.get(timeout=15)
            except queue.Empty:print(json.dumps({'event':'waiting_for_worker_observation'}),flush=True);continue
            if line is None:raise RuntimeError('Orion task ended before artifact: '+''.join(errors)[-2000:])
            try:event=json.loads(line)
            except ValueError:continue
            if event.get('event')=='ready':ready=event;break
            if event.get('event') in ('submitted','working'):print(json.dumps(event),flush=True)
        job=ready.get('job_id');run=ready.get('run_dir','');counts=ready.get('coverage',{}).get('counts',{})
        if not re.fullmatch(r'wrk_[a-f0-9]{32}',job or '') or not re.fullmatch(r'C:\\Users\\Isaia\\AppData\\Local\\SecondBrainOrion\\private\\knowledge-stage-v4\\claude-refresh-[a-z0-9_]+',run) or any(not re.fullmatch(r'[a-f0-9]{64}',ready.get(k,'')) for k in ('registry_sha256','builder_sha256','index_sha256')) or ready['builder_sha256']!=bsha or type(ready.get('index_bytes')) is not int or not 0<ready['index_bytes']<=64*1024*1024 or not re.fullmatch(r'mac-[a-f0-9]{24}-part-\d{5}',ready.get('sample_id','')) or counts.get('discovered')!=len(files):raise ValueError('invalid worker artifact')
        remote_file='/'+run.replace('\\','/')+'/private/'+job+'/out/knowledge.sqlite';archive=temp/'knowledge.sqlite'
        if subprocess.run(['sftp','-o','BatchMode=yes','-b','-','orion'],input=f'get "{remote_file}" "{archive}"\n',capture_output=True,text=True,timeout=180).returncode:raise RuntimeError('artifact transfer failed')
        archive.chmod(0o600);check_snapshot(repo,archive,ready['sample_id']);destination=parent
        if fixture:destination=temp/'fixture';destination.mkdir(mode=0o700)
        record=install(archive,ready,destination,previous,parent);installed=True
        checked=check_snapshot(repo,destination/record['file'],ready['sample_id'])
        verified=True;print(json.dumps({'event':'registered','fixture':fixture,'job_id':job,'counts':counts,'indexed_at':record['indexed_at'],'client':checked}),flush=True)
    finally:
        if process and process.poll() is None and ready is not None:
            try:process.stdin.write(('registered' if verified else 'retain')+'\n');process.stdin.flush();process.wait(timeout=30);terminal=process.returncode!=255
            except (OSError,subprocess.TimeoutExpired):pass
        elif process and process.poll() is not None:terminal=process.returncode!=255
        if not started or terminal:
            issues=[]
            if process and process.returncode not in (None,0):issues.append('Orion task retained or failed')
            if ps(f"$ErrorActionPreference='Stop';Remove-Item -LiteralPath '{rr}','{rb}','{rt}','{ri}' -ErrorAction SilentlyContinue",timeout=30).returncode:issues.append('Orion task files')
            shutil.rmtree(temp)
            if issues:raise RuntimeError('cleanup requires inspection: '+', '.join(issues))
        else:print(json.dumps({'event':'remote_state_unknown','stage':str(temp),'remote_runner':rr,'installed':installed}),file=sys.stderr,flush=True)

if __name__=='__main__':main()
