#!/usr/bin/env python3
"""Build and install a compact, source-linked engineering graph on Orion."""
import base64,datetime,hashlib,json,os,queue,re,secrets,shutil,stat,subprocess,sys,tempfile,threading,uuid
from pathlib import Path
from isolated_memory_refresh_check import ps
from run_orion_memory_graph import private_dir,rename_exclusive

CANDIDATES={'89c9857b671dd9c5a8e16c3bd74163a4157cb845b77d5c8cc250f0c75526cd78':'6e26fd1ffc310c0519fc9bdf',
            '6d3e342f5280ff2367f6da30e7b57bb8ae2c806013b49969b4b33f957cbb5f9e':'fb518007f6c8391f5a9be1b2',
            '64c48968eb85dc9f8b1cb5f139b9fdd7cb91eda4cc20e55937310fcbe3132c07':'f69394215041c7587f8b1362'}

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def read_registration(path):
    s=path.lstat()
    if not stat.S_ISREG(s.st_mode) or path.is_symlink() or s.st_uid!=os.getuid() or s.st_mode&0o077 or s.st_size>16384:raise ValueError('unsafe registration')
    r=json.loads(path.read_text())
    if r.get('format')!='engineering-book-index-v1' or not re.fullmatch(r'wrk_[a-f0-9]{32}',r.get('job_id','')) or any(not re.fullmatch(r'[a-f0-9]{64}',r.get(k,'')) for k in ('sha256','manifest_sha256')) or not set(CANDIDATES).issubset({d['sha256'] for d in r['documents']}):raise ValueError('invalid registration')
    return r

def candidate_links(vault):
    result={};checks={};directory=vault/'Second Brain Projection/Shared Agent Learnings/Candidates'
    for digest,candidate in CANDIDATES.items():
        found=list(directory.glob('*'+candidate[:8]+'.md'))
        if len(found)!=1 or found[0].is_symlink():raise ValueError('candidate graph note missing or ambiguous')
        source=Path.home()/'.memory/vault/Shared-Agent-Learnings'/f'{candidate}.md'
        if source.is_symlink() or digest not in source.read_text() or ('?learning='+candidate) not in found[0].read_text():raise ValueError('candidate source mismatch')
        rel=found[0].relative_to(vault).with_suffix('').as_posix()
        result[digest]={'path':rel,'candidate_id':candidate};checks[str(found[0])]=sha(found[0]);checks[str(source)]=sha(source)
    return result,checks

def main():
    if sys.argv[1:] not in ([],['--fixture']):raise ValueError('only --fixture supported')
    fixture=sys.argv[1:]==['--fixture'];repo=Path(__file__).resolve().parent.parent
    app=Path.home()/'Library/Application Support/SecondBrainBridge';parent=app/'projections';private_dir(app);private_dir(parent)
    regfile=app/'orion-snapshots/engineering-book-pages-remote.json';reg=read_registration(regfile)
    actual=parent/'Obsidian-20261130-overview-v4';private_dir(actual);links,checks=candidate_links(actual)
    stage=Path(tempfile.mkdtemp(prefix='.book-graph-task-',dir=parent)).resolve();task=uuid.uuid4().hex
    token=stage/'token';token.write_text(secrets.token_hex(32));token.chmod(0o600)
    linkfile=stage/'candidate-links.json';linkfile.write_text(json.dumps(links,sort_keys=True));linkfile.chmod(0o600)
    remote='C:/Users/Isaia/AppData/Local/SecondBrainOrion/private/knowledge-stage-v4/memory-typed-prep-20261204-a'
    source=f"C:/Users/Isaia/AppData/Local/SecondBrainOrion/private/claude-indexing-20261127/engineering-book-index-{reg['job_id']}/coverage.json"
    rr=f'{remote}/book-graph-runner-{task}.py';rb=f'{remote}/book-graph-builder-{task}.pyz';rt=f'{remote}/book-graph-token-{task}';rl=f'{remote}/book-graph-links-{task}.json'
    process=None;started=False;terminal=False;ready=None;installed=False
    try:
        cov=stage/'coverage.json';got=subprocess.run(['sftp','-o','BatchMode=yes','-b','-','orion'],input=f'get "/{source}" "{cov}"\n',capture_output=True,text=True,timeout=60)
        if got.returncode or cov.stat().st_size>100000:raise RuntimeError('cannot retrieve book coverage')
        covsha=sha(cov);builder=stage/'builder.pyz'
        subprocess.run([sys.executable,str(repo/'orion/prepare_engineering_book_graph.py'),'--output',str(builder),'--index-sha256',reg['sha256'],'--manifest-sha256',reg['manifest_sha256'],'--coverage-sha256',covsha,'--links-sha256',sha(linkfile)],capture_output=True,text=True,timeout=10,check=True)
        bsha=sha(builder);runner=repo/'orion/task_engineering_book_graph.py';rsha=sha(runner)
        batch=f'put "{runner}" "/{rr}"\nput "{builder}" "/{rb}"\nput "{token}" "/{rt}"\nput "{linkfile}" "/{rl}"\n'
        sent=subprocess.run(['sftp','-o','BatchMode=yes','-b','-','orion'],input=batch,capture_output=True,text=True,timeout=120)
        if sent.returncode:raise RuntimeError('graph task transfer failed')
        program=f"""$ErrorActionPreference='Stop';$r='{rr}';$b='{rb}';$t='{rt}';$l='{rl}';$c='C:/orion/releases/orion-control-plane-everreach-native-20261127/workers/check_private_acl.ps1';
if((Get-FileHash $c -Algorithm SHA256).Hash.ToLower() -ne '89d3f3eb1fc188b8f0458abf73a9546ba6451e1e24f9de27f091762a5738ff5a' -or (Get-FileHash $r -Algorithm SHA256).Hash.ToLower() -ne '{rsha}' -or (Get-FileHash $b -Algorithm SHA256).Hash.ToLower() -ne '{bsha}' -or (Get-FileHash $l -Algorithm SHA256).Hash.ToLower() -ne '{sha(linkfile)}'){{throw 'task pin'}};
foreach($x in @($r,$b,$t,$l)){{if(-not ((& $c -Path $x|ConvertFrom-Json).private_allowlist_pass)){{throw 'task ACL'}}}};
& 'C:/Users/Isaia/AppData/Local/Programs/Python/Python311/python.exe' $r '{reg['job_id']}' '{reg['sha256']}' '{reg['manifest_sha256']}' '{covsha}' $l '{sha(linkfile)}' $b '{bsha}' $t;exit $LASTEXITCODE"""
        encoded=base64.b64encode(program.encode('utf-16le')).decode('ascii')
        process=subprocess.Popen(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=5','orion','powershell','-NoProfile','-NonInteractive','-EncodedCommand',encoded],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,bufsize=1)
        started=True;lines=queue.Queue();errors=[]
        def read_lines():
            for line in process.stdout:lines.put(line)
            lines.put(None)
        def read_errors():
            for line in process.stderr:errors.append(line[-1000:])
        threading.Thread(target=read_lines,daemon=True).start();threading.Thread(target=read_errors,daemon=True).start()
        while True:
            try:line=lines.get(timeout=15)
            except queue.Empty:print(json.dumps({'event':'waiting_for_worker_observation'}),flush=True);continue
            if line is None:raise RuntimeError('Orion graph task ended before artifact: '+''.join(errors)[-2000:])
            try:event=json.loads(line)
            except ValueError:continue
            if event.get('event')=='ready':ready=event;break
            if event.get('event') in ('submitted','working'):print(json.dumps(event),flush=True)
        job=ready.get('job_id');run=ready.get('run_dir','');coverage=ready.get('coverage',{})
        if not re.fullmatch(r'wrk_[a-f0-9]{32}',job or '') or not re.fullmatch(r'C:\\Users\\Isaia\\AppData\\Local\\SecondBrainOrion\\private\\knowledge-stage-v4\\book-graph-[a-z0-9_]+',run):raise ValueError('unsafe graph artifact identity')
        indexed=datetime.datetime.fromisoformat(reg['indexed_at'].replace('Z','+00:00')).astimezone(datetime.timezone.utc).strftime('%Y%m%d-%H%M%S');prefix='Second Brain Projection/Engineering Books '+indexed
        if (coverage.get('format')!='engineering-book-graph-v1' or coverage.get('prefix')!=prefix or coverage.get('index_sha256')!=reg['sha256'] or coverage.get('manifest_sha256')!=reg['manifest_sha256'] or coverage.get('indexed_at')!=reg['indexed_at'] or coverage.get('documents')!=reg['counts']['documents'] or coverage.get('page_links')!=reg['note_count'] or coverage.get('graph_files')!=reg['counts']['documents']+1 or any(coverage.get(k)!=reg['counts'][k] for k in ('text_pages','empty_pages','failed_pages')) or not re.fullmatch(r'[a-f0-9]{64}',coverage.get('archive_sha256','')) or type(ready.get('artifact_bytes')) is not int or not 0<ready['artifact_bytes']<=64*1024*1024):raise ValueError('graph coverage mismatch')
        remote_file='/'+run.replace('\\','/')+'/private/'+job+'/out/engineering-book-graph.tar.gz';archive=stage/'graph.tar.gz'
        fetched=subprocess.run(['sftp','-o','BatchMode=yes','-b','-','orion'],input=f'get "{remote_file}" "{archive}"\n',capture_output=True,text=True,timeout=180)
        if fetched.returncode or archive.stat().st_size!=ready['artifact_bytes'] or sha(archive)!=coverage['archive_sha256']:raise ValueError('graph transfer mismatch')
        sys.path.insert(0,str(repo/'orion'));from extract_vault_stage import extract
        extracted=extract(archive,stage/'extracted',coverage['archive_sha256'])
        if extracted['notes']!=reg['counts']['documents']+1 or extracted['staging_manifest_sha256']!=coverage['graph_manifest_sha256']:raise ValueError('graph extraction mismatch')
        if read_registration(regfile)!=reg or any(sha(Path(p))!=h for p,h in checks.items()):raise ValueError('source changed during graph build')
        if fixture:
            vault=stage/'fixture-vault';vault.mkdir(mode=0o700);(vault/'Second Brain Projection').mkdir(mode=0o700)
        else:vault=actual
        dest=vault/'Second Brain Projection';info=dest.lstat()
        if not stat.S_ISDIR(info.st_mode) or dest.is_symlink() or info.st_uid!=os.getuid():raise ValueError('unsafe graph destination')
        src=stage/'extracted'/prefix;target=vault/prefix
        if not src.is_dir() or src.is_symlink():raise ValueError('missing staged graph layer')
        rename_exclusive(src,target);installed=True
        print(json.dumps({'event':'installed','fixture':fixture,'job_id':job,'vault':str(vault),'coverage':coverage}),flush=True)
    finally:
        if process and process.poll() is None and ready is not None:
            try:process.stdin.write(('installed' if installed else 'retain')+'\n');process.stdin.flush();process.wait(timeout=30);terminal=process.returncode!=255
            except (OSError,subprocess.TimeoutExpired):pass
        elif process and process.poll() is not None:terminal=process.returncode!=255
        if not started or terminal:
            issues=[]
            if process and process.returncode not in (None,0):issues.append('Orion graph task retained or failed')
            if ps(f"$ErrorActionPreference='Stop';Remove-Item -LiteralPath '{rr}','{rb}','{rt}','{rl}' -ErrorAction SilentlyContinue",timeout=30).returncode:issues.append('Orion temporary files')
            shutil.rmtree(stage)
            if issues:raise RuntimeError('graph cleanup requires inspection: '+', '.join(issues))
        else:print(json.dumps({'event':'remote_state_unknown','stage':str(stage),'remote_runner':rr,'installed':installed}),file=sys.stderr,flush=True)

if __name__=='__main__':main()
