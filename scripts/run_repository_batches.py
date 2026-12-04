#!/usr/bin/env python3
"""Run finite verified Orion repository batches with durable job checkpoints."""
import argparse,fcntl,hashlib,json,os,re,stat,subprocess,sys,tempfile,time,urllib.error,uuid
from pathlib import Path
from import_orion_snapshot import call,private_dir
from register_orion_repository_batch import BASE,CHECKER,CHECKER_HASH,STAGE_BUNDLES,WINDOWS,completed,powershell,register

BUNDLE='repository-stage-85fa3d3b731e.pyz';BUNDLE_SHA=STAGE_BUNDLES[BUNDLE]
VERIFIER='C:/Users/Isaia/AppData/Local/SecondBrainOrion/private/knowledge-stage-v4/repository-typed-prep-20261130-v1/verify_repository_stage.py'
VERIFIER_SHA='5ee82e0fae5219cb488eb736e83a0dedaf3f9ae295312ecb58e57cdaa3491252'
PREPARE='repository-prepare-index-13968aeca1d84f47b63cb8c468dc7624.py'
PREPARE_SHA='124424a0111901e15a5c9f64d63197ead3b893945e9316704e5e0f187ac05339'
HEX=re.compile(r'[a-f0-9]{64}\Z');JOB=re.compile(r'job_[a-f0-9]{32}\Z')
CONTROL_SHA='8ca1eed7b4e931ef5cdb7c5f82b833345c7af8360db5b1c5d4142c890b283ceb'

def write_state(path,state):
    fd,name=tempfile.mkstemp(prefix='.run-',dir=path.parent)
    try:
        with os.fdopen(fd,'w') as f:json.dump(state,f,sort_keys=True);f.flush();os.fsync(f.fileno())
        os.replace(name,path)
    finally:Path(name).unlink(missing_ok=True)

def event(**values):print(json.dumps(values),flush=True)

def preflight(batch,inventory):
    ps=f"""$ErrorActionPreference='Stop';$d='C:/Users/Isaia/Documents/Coding';$p='{WINDOWS}';$c='{CHECKER}';$v='{VERIFIER}';
$n=@(Get-ChildItem -LiteralPath $d -Directory -Force|Where-Object {{$_.Name -notlike '.*' -and -not ($_.Attributes -band [IO.FileAttributes]::ReparsePoint)}}|Select-Object -ExpandProperty Name);
$a=& $c -Path $p|ConvertFrom-Json;[pscustomobject]@{{names=$n;private=$a.private_allowlist_pass;checker=(Get-FileHash $c -Algorithm SHA256).Hash.ToLower();bundle=(Get-FileHash (Join-Path $p '{BUNDLE}') -Algorithm SHA256).Hash.ToLower();verifier=(Get-FileHash $v -Algorithm SHA256).Hash.ToLower();prepare=(Get-FileHash (Join-Path $p '{PREPARE}') -Algorithm SHA256).Hash.ToLower();stage_exists=(Test-Path (Join-Path $p 'repository-batch{batch}-85fa3d3b'));index_exists=(Test-Path (Join-Path $p 'repository-index-batch{batch}'))}}|ConvertTo-Json -Depth 4 -Compress"""
    r=powershell(ps);names=sorted(r['names'],key=lambda x:(x.casefold(),x));h=hashlib.sha256(json.dumps(names,ensure_ascii=True,separators=(',',':')).encode()).hexdigest()
    if h!=inventory or len(names)!=170 or batch>=len(names) or not r['private'] or r['stage_exists'] or r['index_exists'] or any(r[k]!=v for k,v in {'checker':CHECKER_HASH,'bundle':BUNDLE_SHA,'verifier':VERIFIER_SHA,'prepare':PREPARE_SHA}.items()):raise ValueError('preflight inventory, pin, ACL or destination check failed')

def stage_acl(batch,manifest):
    if not HEX.fullmatch(manifest):raise ValueError('invalid manifest hash')
    ps=f"""$ErrorActionPreference='Stop';$p='{WINDOWS}\\repository-batch{batch}-85fa3d3b';$c='{CHECKER}';$v='{VERIFIER}';$h='{WINDOWS}\\{PREPARE}';
if((Get-FileHash $c -Algorithm SHA256).Hash.ToLower() -ne '{CHECKER_HASH}' -or (Get-FileHash $v -Algorithm SHA256).Hash.ToLower() -ne '{VERIFIER_SHA}' -or (Get-FileHash $h -Algorithm SHA256).Hash.ToLower() -ne '{PREPARE_SHA}' -or (Get-FileHash (Join-Path $p 'manifest.json') -Algorithm SHA256).Hash.ToLower() -ne '{manifest}'){{throw 'pin'}};
$a=& $c -Path $p -Recurse|ConvertFrom-Json;$b=& $c -Path $h|ConvertFrom-Json;[pscustomobject]@{{private=($a.private_allowlist_pass -and $b.private_allowlist_pass);entries=$a.entries_checked}}|ConvertTo-Json -Compress"""
    r=powershell(ps)
    if r.get('private') is not True:raise ValueError('staged ACL rejected')

def confirm_rate_control():
    # This exact Orion release checks its limit and returns 429 before it
    # dispatches the requested job. Do not assume that for an unknown server.
    ps="""$p='C:/orion/releases/orion-control-plane-everreach-native-20261127/control-api/orion_control_api.py';$h=Invoke-RestMethod -Uri 'http://127.0.0.1:8788/api/health';$x=Get-CimInstance Win32_Process -Filter ('ProcessId='+$h.pid);[pscustomobject]@{sha=(Get-FileHash $p -Algorithm SHA256).Hash.ToLower();command=$x.CommandLine}|ConvertTo-Json -Compress"""
    r=powershell(ps)
    if r.get('sha')!=CONTROL_SHA or 'C:\\orion\\releases\\orion-control-plane-everreach-native-20261127\\control-api\\orion_control_api.py' not in r.get('command',''):raise ValueError('rate-limit handler identity changed')

def job_absent(identifier):
    try:call('agents.status',{'job_id':identifier})
    except urllib.error.HTTPError as error:
        try:body=json.loads(error.read(4096))
        except (ValueError,UnicodeError):raise RuntimeError('cannot establish job absence') from error
        if error.code==500 and body.get('ok') is False and body.get('error')=='job not found: '+identifier:return True
        raise RuntimeError('cannot establish job absence') from error
    return False

def rate_limited(error):
    if not isinstance(error,urllib.error.HTTPError) or error.code!=429:return False
    try:body=json.loads(error.read(4096))
    except (ValueError,UnicodeError):return False
    return body.get('ok') is False and body.get('error')=='rate limit exceeded for agents.start: 30/hour'

def job(state,path,batch,phase,command):
    jobs=state['batches'].setdefault(str(batch),{}).setdefault('jobs',{});saved=jobs.get(phase)
    if saved is None:
        saved={'id':'job_'+uuid.uuid4().hex,'command':command,'submitted':False};jobs[phase]=saved;write_state(path,state)
        submit=True
    else:
        if not JOB.fullmatch(saved.get('id','')) or saved.get('command')!=command:raise ValueError('checkpoint job identity mismatch')
        submit=saved.get('rate_limited') is True
    while submit:
        if saved.get('rate_limited'):
            confirm_rate_control()
            if not job_absent(saved['id']):
                saved.pop('rate_limited',None);saved['submitted']=True;write_state(path,state);break
        event(batch=batch,phase=phase,event='submitting',job_id=saved['id'])
        try:
            response=call('agents.start',{'job_id':saved['id'],'command':command,'cwd':'/mnt/c/orion/workspaces','actor':'second-brain-repository-'+phase})
            if response.get('job_id')!=saved['id']:raise ValueError('unexpected submitted job identity')
            saved['submitted']=True;saved.pop('rate_limited',None);write_state(path,state);break
        except Exception as error:
            if rate_limited(error):
                confirm_rate_control()
                if not job_absent(saved['id']):raise RuntimeError('rate-limited job unexpectedly exists')
                saved['rate_limited']=True;write_state(path,state)
                event(batch=batch,phase=phase,event='rate_limited_waiting',job_id=saved['id'],retry_after_seconds=45)
                time.sleep(45);continue
            event(batch=batch,phase=phase,event='submission_state_unknown',job_id=saved['id']);raise
    last=0
    while True:
        try:r=call('agents.status',{'job_id':saved['id']})
        except Exception as e:
            event(batch=batch,phase=phase,event='observation_error',job_id=saved['id'],error=type(e).__name__);raise RuntimeError('job state unknown; resume with this checkpoint') from e
        if r.get('job_id')!=saved['id'] or r.get('command')!=command:raise ValueError('observed job identity mismatch')
        status=r.get('status')
        if status not in ('running','queued'):
            if status!='completed' or r.get('exit_code')!=0:raise RuntimeError('Orion job ended unsuccessfully: '+str(status))
            _,result=completed(saved['id']);saved['submitted']=True;saved['complete']=True;write_state(path,state);return result
        if time.monotonic()-last>=30:event(batch=batch,phase=phase,event='working',job_id=saved['id'],status=status);last=time.monotonic()
        time.sleep(10)

def run_batch(batch,count,state,path,root,inventory):
    entry=state['batches'].setdefault(str(batch),{})
    if entry.get('registered'):
        r=register(batch,entry['jobs']['stage']['id'],entry['jobs']['index']['id'])
        if not r.get('registered'):raise ValueError('registered checkpoint mismatch')
        event(batch=batch,event='already_registered',note_count=r['note_count']);return
    if not entry.get('jobs'):
        if (root/f'orion-repos-{batch}-remote.json').exists():raise ValueError('registration exists outside checkpoint')
        preflight(batch,inventory);entry['preflight']=True;write_state(path,state)
    stage_path=BASE+f'repository-batch{batch}-85fa3d3b';index_path=BASE+f'repository-index-batch{batch}/knowledge.sqlite'
    staged=job(state,path,batch,'stage',['python3',BASE+BUNDLE,'--source','/mnt/c/Users/Isaia/Documents/Coding','--destination',stage_path,'--start',str(batch),'--max-projects',str(count)])
    manifest=staged.get('manifest_sha256');items=staged.get('counts',{}).get('included_files')
    expected_next=batch+count if batch+count<170 else None
    if not HEX.fullmatch(manifest or '') or staged.get('project_inventory_sha256')!=inventory or staged.get('start_index')!=batch or staged.get('next_index')!=expected_next or staged.get('total_projects')!=170 or type(items)!=int or items<1:raise ValueError('staging coverage mismatch')
    stage_acl(batch,manifest)
    verifier='/mnt/c/Users/Isaia/AppData/Local/SecondBrainOrion/private/knowledge-stage-v4/repository-typed-prep-20261130-v1/verify_repository_stage.py'
    checked=job(state,path,batch,'verify',['python3',verifier,'--source','/mnt/c/Users/Isaia/Documents/Coding','--staged',stage_path,'--manifest-sha256',manifest])
    if checked.get('verified') is not True or checked.get('verified_files')!=items or checked.get('manifest_sha256')!=manifest or checked.get('project_inventory_sha256')!=inventory:raise ValueError('independent verification mismatch')
    prep=job(state,path,batch,'prepare',['python3',BASE+PREPARE,'--batch',str(batch),'--stage','85fa3d3b','--manifest',manifest])
    if not all(prep.get(k) is True for k in ('stage_private','manifest_verified','output_private')):raise ValueError('index preparation mismatch')
    stage_acl(batch,manifest)
    indexed=job(state,path,batch,'index',['python3',BASE+'repository-build-index-v1.py','--source',stage_path+'/notes','--output',index_path,'--source-id',f'orion-repos-{batch}'])
    if indexed.get('source_id')!=f'orion-repos-{batch}' or int(indexed.get('note_count','0'))!=items:raise ValueError('index count mismatch')
    result=register(batch,entry['jobs']['stage']['id'],entry['jobs']['index']['id'])
    if result.get('registered') is not True or result.get('note_count')!=items:raise ValueError('registration mismatch')
    # Read one exact node through the same client used by agents, not through
    # a copied or simulated index. The ID is obtained from the pinned manifest.
    ps=f"""$p='{WINDOWS}\\repository-batch{batch}-85fa3d3b\\manifest.json';if((Get-FileHash $p -Algorithm SHA256).Hash.ToLower() -ne '{manifest}'){{throw 'manifest changed'}};$m=Get-Content -Raw -LiteralPath $p|ConvertFrom-Json;[pscustomobject]@{{id=$m.files[0].staged_file}}|ConvertTo-Json -Compress"""
    sample=powershell(ps).get('id','')
    if not re.fullmatch(r'[a-f0-9]{64}\.md',sample):raise ValueError('invalid sample ID')
    js="""import {readOrionRepository} from './agent/orion-repository-search.mjs';const p=await readOrionRepository(process.env.NODE_ID,{batch:Number(process.env.BATCH),limit:100});if(p.id!==process.env.NODE_ID||p.batch!==Number(process.env.BATCH))throw Error('sample mismatch');console.log(JSON.stringify({read:true}));"""
    env=os.environ.copy();env.update({'NODE_ID':sample[:-3],'BATCH':str(batch)})
    test=subprocess.run(['node','--input-type=module','-e',js],cwd=Path(__file__).resolve().parent.parent,env=env,capture_output=True,text=True,timeout=60)
    if test.returncode or json.loads(test.stdout).get('read') is not True:raise RuntimeError('registered source read failed')
    entry.update({'registered':True,'note_count':items,'manifest_sha256':manifest,'next_index':expected_next});write_state(path,state)
    event(batch=batch,event='registered',note_count=items,verified_source_read=True,next_index=expected_next)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--start',type=int,required=True);p.add_argument('--stop',type=int,required=True);p.add_argument('--resume',action='store_true');a=p.parse_args()
    if not 0<=a.start<a.stop<=170 or a.start%5!=1:raise ValueError('invalid batch range')
    app=Path.home()/'Library/Application Support/SecondBrainBridge';root=app/'orion-snapshots';private_dir(app);private_dir(root)
    first=root/'orion-repos-0-remote.json';s=first.lstat()
    if not stat.S_ISREG(s.st_mode) or first.is_symlink() or s.st_uid!=os.getuid() or s.st_mode&0o077:raise ValueError('unsafe baseline registration')
    inventory=json.loads(first.read_text()).get('source_project_inventory_sha256','')
    if not HEX.fullmatch(inventory):raise ValueError('invalid baseline inventory')
    directory=app/'repository-batch-runs';directory.mkdir(mode=0o700,exist_ok=True);private_dir(directory);path=directory/f'batches-{a.start}-{a.stop}.json';lock=directory/'repository-batches.lock'
    fd=os.open(lock,os.O_CREAT|os.O_RDWR|getattr(os,'O_NOFOLLOW',0),0o600)
    with os.fdopen(fd,'r+') as guard:
        fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if path.exists():
            if not a.resume:raise ValueError('checkpoint exists; use --resume')
            s=path.lstat()
            if not stat.S_ISREG(s.st_mode) or path.is_symlink() or s.st_uid!=os.getuid() or s.st_mode&0o077 or s.st_size>1024*1024:raise ValueError('unsafe checkpoint')
            state=json.loads(path.read_text())
            if state.get('format')!='orion-repository-batches-v1' or state.get('start')!=a.start or state.get('stop')!=a.stop or state.get('inventory')!=inventory:raise ValueError('checkpoint identity mismatch')
        else:
            if a.resume:raise ValueError('checkpoint does not exist')
            state={'format':'orion-repository-batches-v1','start':a.start,'stop':a.stop,'inventory':inventory,'batches':{}};write_state(path,state)
        for batch in range(a.start,a.stop,5):run_batch(batch,min(5,a.stop-batch),state,path,root,inventory)
        event(event='complete',start=a.start,stop=a.stop,batches=len(state['batches']))

if __name__=='__main__':main()
