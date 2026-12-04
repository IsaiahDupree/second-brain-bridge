#!/usr/bin/env python3
"""Build and add a compact graph for newer verified repository batches."""
import argparse,base64,datetime,hashlib,json,os,queue,re,secrets,shutil,stat,subprocess,sys,tempfile,threading,uuid
from pathlib import Path
from isolated_memory_refresh_check import ps
from run_orion_memory_graph import private_dir,rename_exclusive

HEX=re.compile(r'[a-f0-9]{64}\Z')

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def registrations(root,start):
    result=[]
    batches=sorted(int(m.group(1)) for p in root.glob('orion-repos-*-remote.json') if (m:=re.fullmatch(r'orion-repos-(\d+)-remote\.json',p.name)) and start<=int(m.group(1))<170 and int(m.group(1))%5==1)
    if not batches or batches[0]!=start or batches!=list(range(start,batches[-1]+1,5)) or len(batches)>20:raise ValueError('repository batches are missing or noncontiguous')
    for batch in batches:
        p=root/f'orion-repos-{batch}-remote.json';s=p.lstat()
        if not stat.S_ISREG(s.st_mode) or p.is_symlink() or s.st_uid!=os.getuid() or s.st_mode&0o077 or s.st_size>8192:raise ValueError('unsafe registration')
        r=json.loads(p.read_text())
        if r.get('source_id')!=f'orion-repos-{batch}' or r.get('start_index')!=batch or any(not HEX.fullmatch(r.get(k,'')) for k in ('sha256','stage_manifest_sha256','source_project_inventory_sha256')) or not re.fullmatch(r'job_[a-f0-9]{32}',r.get('job_id','')) or type(r.get('note_count')) is not int or not 1<=r['note_count']<=50000 or r.get('coverage')!='filtered_orion_coding_batch_snapshot':raise ValueError('invalid registration')
        result.append(r)
    if len({r['source_project_inventory_sha256'] for r in result})!=1:raise ValueError('inventory mismatch')
    return result

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--fixture',action='store_true');parser.add_argument('--start-batch',type=int,default=121);args=parser.parse_args()
    if not 121<=args.start_batch<170 or args.start_batch%5!=1:raise ValueError('invalid starting batch')
    fixture=args.fixture;repo=Path(__file__).resolve().parent.parent;app=Path.home()/'Library/Application Support/SecondBrainBridge';parent=app/'projections';root=app/'orion-snapshots';private_dir(app);private_dir(parent);private_dir(root)
    regs=registrations(root,args.start_batch);batches=[r['start_index'] for r in regs];vault=parent/'Obsidian-20261130-overview-v4';private_dir(vault)
    anchor=vault/'Second Brain Projection/Repository Snapshots/Repository Snapshots.md'
    if not anchor.is_file() or anchor.is_symlink():raise ValueError('existing repository graph anchor missing')
    anchor_sha=sha(anchor);stage=Path(tempfile.mkdtemp(prefix='.repository-delta-task-',dir=parent)).resolve();task=uuid.uuid4().hex
    regfile=stage/'registrations.json';regfile.write_text(json.dumps(regs,sort_keys=True));regfile.chmod(0o600);rsha=sha(regfile)
    token=stage/'token';token.write_text(secrets.token_hex(32));token.chmod(0o600);builder=stage/'builder.pyz'
    subprocess.run([sys.executable,str(repo/'orion/prepare_repository_delta_graph.py'),'--output',str(builder),'--registrations-sha256',rsha],capture_output=True,text=True,timeout=10,check=True)
    runner=repo/'orion/task_repository_delta_graph.py';runnersha=sha(runner);bsha=sha(builder)
    remote='C:/Users/Isaia/AppData/Local/SecondBrainOrion/private/knowledge-stage-v4/memory-typed-prep-20261204-a';rr=f'{remote}/repo-delta-runner-{task}.py';rb=f'{remote}/repo-delta-builder-{task}.pyz';rt=f'{remote}/repo-delta-token-{task}';ri=f'{remote}/repo-delta-register-{task}.json'
    process=None;started=False;terminal=False;ready=None;installed=False
    try:
        batch=f'put "{runner}" "/{rr}"\nput "{builder}" "/{rb}"\nput "{token}" "/{rt}"\nput "{regfile}" "/{ri}"\n'
        if subprocess.run(['sftp','-o','BatchMode=yes','-b','-','orion'],input=batch,capture_output=True,text=True,timeout=120).returncode:raise RuntimeError('task transfer failed')
        program=f"""$ErrorActionPreference='Stop';$r='{rr}';$b='{rb}';$t='{rt}';$i='{ri}';$c='C:/orion/releases/orion-control-plane-everreach-native-20261127/workers/check_private_acl.ps1';
if((Get-FileHash $c -Algorithm SHA256).Hash.ToLower() -ne '89d3f3eb1fc188b8f0458abf73a9546ba6451e1e24f9de27f091762a5738ff5a' -or (Get-FileHash $r -Algorithm SHA256).Hash.ToLower() -ne '{runnersha}' -or (Get-FileHash $b -Algorithm SHA256).Hash.ToLower() -ne '{bsha}' -or (Get-FileHash $i -Algorithm SHA256).Hash.ToLower() -ne '{rsha}'){{throw 'task pin'}};
foreach($x in @($r,$b,$t,$i)){{if(-not ((& $c -Path $x|ConvertFrom-Json).private_allowlist_pass)){{throw 'task ACL'}}}};
& 'C:/Users/Isaia/AppData/Local/Programs/Python/Python311/python.exe' $r $i '{rsha}' $b '{bsha}' $t;exit $LASTEXITCODE"""
        encoded=base64.b64encode(program.encode('utf-16le')).decode('ascii');process=subprocess.Popen(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=5','orion','powershell','-NoProfile','-NonInteractive','-EncodedCommand',encoded],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,bufsize=1);started=True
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
            if line is None:raise RuntimeError('Orion graph ended before artifact: '+''.join(errors)[-2000:])
            try:event=json.loads(line)
            except ValueError:continue
            if event.get('event')=='ready':ready=event;break
            if event.get('event') in ('submitted','working'):print(json.dumps(event),flush=True)
        job=ready.get('job_id');run=ready.get('run_dir','');cov=ready.get('coverage',{})
        latest=max(datetime.datetime.fromisoformat(r['indexed_at'].replace('Z','+00:00')).astimezone(datetime.timezone.utc) for r in regs);prefix='Second Brain Projection/Repository Update '+latest.strftime('%Y%m%d-%H%M%S')
        if not re.fullmatch(r'wrk_[a-f0-9]{32}',job or '') or not re.fullmatch(r'C:\\Users\\Isaia\\AppData\\Local\\SecondBrainOrion\\private\\knowledge-stage-v4\\repository-delta-[a-z0-9_]+',run) or cov.get('format')!='repository-delta-graph-v1' or cov.get('prefix')!=prefix or cov.get('registrations_sha256')!=rsha or cov.get('batches')!=batches or cov.get('source_records')!=sum(r['note_count'] for r in regs) or type(cov.get('projects')) is not int or cov['projects']<1 or cov.get('graph_files')!=cov['projects']+1 or not HEX.fullmatch(cov.get('archive_sha256','')) or type(ready.get('artifact_bytes')) is not int or not 0<ready['artifact_bytes']<=64*1024*1024:raise ValueError('graph coverage mismatch')
        remote_file='/'+run.replace('\\','/')+'/private/'+job+'/out/repository-delta-graph.tar.gz';archive=stage/'graph.tar.gz'
        if subprocess.run(['sftp','-o','BatchMode=yes','-b','-','orion'],input=f'get "{remote_file}" "{archive}"\n',capture_output=True,text=True,timeout=180).returncode or archive.stat().st_size!=ready['artifact_bytes'] or sha(archive)!=cov['archive_sha256']:raise ValueError('graph transfer mismatch')
        sys.path.insert(0,str(repo/'orion'));from extract_vault_stage import extract
        extracted=extract(archive,stage/'extracted',cov['archive_sha256'])
        if extracted['notes']!=cov['graph_files'] or extracted['staging_manifest_sha256']!=cov['graph_manifest_sha256']:raise ValueError('graph extraction mismatch')
        if registrations(root,args.start_batch)!=regs or sha(anchor)!=anchor_sha:raise ValueError('graph source changed')
        layer=stage/'extracted'/prefix;files=list(layer.rglob('*.md'));refs=[]
        for p in files:refs.extend(re.findall(r'\?repository_file=([a-f0-9]{64})&batch=(\d+)',p.read_text()))
        if len(files)!=cov['graph_files'] or len(refs)!=cov['source_records'] or len(set(refs))!=len(refs) or any(int(b) not in batches for _,b in refs):raise ValueError('graph source links mismatch')
        if fixture:
            destination=stage/'fixture-vault';destination.mkdir(mode=0o700);(destination/'Second Brain Projection').mkdir(mode=0o700)
        else:destination=vault
        dest=destination/'Second Brain Projection';s=dest.lstat()
        if not stat.S_ISDIR(s.st_mode) or dest.is_symlink() or s.st_uid!=os.getuid():raise ValueError('unsafe destination')
        rename_exclusive(layer,destination/prefix);installed=True
        print(json.dumps({'event':'installed','fixture':fixture,'job_id':job,'vault':str(destination),'coverage':cov}),flush=True)
    finally:
        if process and process.poll() is None and ready is not None:
            try:process.stdin.write(('installed' if installed else 'retain')+'\n');process.stdin.flush();process.wait(timeout=30);terminal=process.returncode!=255
            except (OSError,subprocess.TimeoutExpired):pass
        elif process and process.poll() is not None:terminal=process.returncode!=255
        if not started or terminal:
            issues=[]
            if process and process.returncode not in (None,0):issues.append('Orion graph task retained or failed')
            if ps(f"$ErrorActionPreference='Stop';Remove-Item -LiteralPath '{rr}','{rb}','{rt}','{ri}' -ErrorAction SilentlyContinue",timeout=30).returncode:issues.append('Orion task files')
            shutil.rmtree(stage)
            if issues:raise RuntimeError('graph cleanup requires inspection: '+', '.join(issues))
        else:print(json.dumps({'event':'remote_state_unknown','stage':str(stage),'remote_runner':rr,'installed':installed}),file=sys.stderr,flush=True)

if __name__=='__main__':main()
