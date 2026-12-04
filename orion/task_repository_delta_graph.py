#!/usr/bin/env python3
"""Build a compact repository graph through an isolated Orion worker."""
import hashlib,json,os,queue,re,shutil,socket,subprocess,sys,tempfile,threading,time,urllib.request,uuid
from pathlib import Path

OLD=Path('C:/orion/releases/orion-control-plane-everreach-native-20261127')
PRIVATE=Path('C:/Users/Isaia/AppData/Local/SecondBrainOrion/private')
CHECKER_SHA='89d3f3eb1fc188b8f0458abf73a9546ba6451e1e24f9de27f091762a5738ff5a'
HEX=re.compile(r'[a-f0-9]{64}\Z')

def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()

def main():
    if sys.platform!='win32' or len(sys.argv)!=6:raise ValueError('invalid task arguments')
    registrations=Path(sys.argv[1]).resolve(strict=True);rsha=sys.argv[2];builder=Path(sys.argv[3]).resolve(strict=True);bsha=sys.argv[4];token=Path(sys.argv[5]).resolve(strict=True)
    if not HEX.fullmatch(rsha) or not HEX.fullmatch(bsha) or sha(registrations)!=rsha or sha(builder)!=bsha:raise ValueError('input pin mismatch')
    old=OLD.resolve(strict=True);parent=(PRIVATE/'knowledge-stage-v4').resolve(strict=True);store=(PRIVATE/'claude-indexing-20261127').resolve(strict=True);checker=old/'workers/check_private_acl.ps1'
    if sha(checker)!=CHECKER_SHA:raise ValueError('checker pin mismatch')
    def acl(p,recurse=False):
        shell=Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe';args=[str(shell),'-NoProfile','-NonInteractive','-File',str(checker),'-Path',str(p)]
        if recurse:args.append('-Recurse')
        if json.loads(subprocess.run(args,capture_output=True,text=True,timeout=180,check=True).stdout).get('private_allowlist_pass') is not True:raise ValueError('private ACL rejected')
    for p in (parent,store,registrations,builder,token):acl(p)
    regs=json.loads(registrations.read_text(encoding='utf8'))
    if not isinstance(regs,list) or not 1<=len(regs)<=20:raise ValueError('invalid registrations')
    for reg in regs:
        match=re.fullmatch(r'orion-repos-(0|[1-9][0-9]{0,5})',reg.get('source_id',''))
        if not match or int(match.group(1))>100000 or not HEX.fullmatch(reg.get('sha256','')) or not HEX.fullmatch(reg.get('stage_manifest_sha256','')):raise ValueError('invalid registration')
        batch=int(match.group(1));idx=store/f'repository-index-batch{batch}'/'knowledge.sqlite'
        if sha(idx)!=reg['sha256']:raise ValueError('index pin mismatch')
        manifests=[store/f'repository-batch{batch}-{v}'/'manifest.json' for v in ('e48fbc5b','8e7a05f7','85fa3d3b','recovered')]
        matches=[p for p in manifests if p.is_file() and not p.is_symlink() and sha(p)==reg['stage_manifest_sha256']]
        if len(matches)!=1:raise ValueError('manifest pin mismatch')
        for p in (idx.parent,idx,matches[0].parent,matches[0]):
            if p.resolve(strict=True)!=p or p.is_symlink() or getattr(p.lstat(),'st_file_attributes',0)&0x400:raise ValueError('unsafe snapshot path')
            acl(p)
    if token.stat().st_size!=64 or not re.fullmatch(r'[a-f0-9]{64}',token.read_text('ascii')):raise ValueError('invalid token')
    os.environ['ORION_CONTROL_HOME']='C:/orion/control';sys.path.insert(0,str(old))
    from shared.receipt import append_receipt,build_receipt,utc_now
    cid='cmd_'+uuid.uuid4().hex;started=utc_now();params={'registrations_sha256':rsha,'builder_sha256':bsha}
    append_receipt(build_receipt('orion-control','task.repository_delta_graph','running',command_id=cid,actor='second-brain-operator',params=params,started_at=started))
    run=Path(tempfile.mkdtemp(prefix='repository-delta-',dir=parent)).resolve();process=None;terminal=False;ack=False;jid=None
    try:
        acl(run);root=run/'runtime';root.mkdir()
        for n in ('control-api','workers','shared','modeling','host-agent'):shutil.copytree(old/n,root/n,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        home=run/'control';home.mkdir();work=run/'work';(work/'jobs').mkdir(parents=True);(work/'inputs').mkdir();private=run/'private';private.mkdir();source=run/'source';source.mkdir()
        shutil.copyfile(registrations,source/'registrations.json')
        if sha(source/'registrations.json')!=rsha:raise ValueError('registration transfer changed')
        api_token=token.read_text('ascii');tokenfile=home/'token';tokenfile.write_text(api_token,encoding='ascii');copychecker=root/'workers/check_private_acl.ps1';python=Path(sys.executable).resolve(strict=True);handler=root/'workers/knowledge_worker.py';registry=run/'registry.json'
        entry={'source_root':str(source),'builder_path':str(builder),'builder_sha256':bsha,'python_path':str(python),'python_sha256':sha(python),'handler_sha256':sha(handler),'acl_checker_path':str(copychecker),'acl_checker_sha256':sha(copychecker)}
        registry.write_text(json.dumps({'schema_version':'1.0','vaults':{'repository-delta-graph':entry}}),encoding='utf8');acl(run,True)
        env=os.environ.copy();env.pop('ORION_CONTROL_TOKEN',None);env.update({'ORION_CONTROL_HOME':str(home),'ORION_CONTROL_TOKEN_FILE':str(tokenfile),'ORION_CONTROL_BIND':'127.0.0.1','ORION_CONTROL_PORT':'18803','ORION_WORKER_HOME':str(work),'ORION_WORKER_INPUT_ROOT':str(work/'inputs'),'ORION_WORKER_MIN_FREE_DISK_GB':'100','ORION_KNOWLEDGE_JOBS_ROOT':str(private),'ORION_KNOWLEDGE_INDEX_REGISTRY':str(registry),'ORION_KNOWLEDGE_ACL_CHECKER_SHA256':sha(copychecker)})
        def api(topic,values):
            req=urllib.request.Request('http://127.0.0.1:18803/api/services/orion/'+topic,data=json.dumps({'params':values,'actor':'repository-delta-graph'}).encode(),headers={'Authorization':'Bearer '+api_token,'Content-Type':'application/json'},method='POST')
            with urllib.request.urlopen(req,timeout=30) as response:data=json.load(response)
            if data.get('ok') is not True:raise RuntimeError('worker request failed')
            return data['result']
        with socket.socket() as probe:probe.bind(('127.0.0.1',18803))
        with (run/'stdout.log').open('w') as stdout,(run/'stderr.log').open('w') as stderr:
            process=subprocess.Popen([sys.executable,str(root/'control-api/orion_control_api.py')],cwd=root,env=env,stdout=stdout,stderr=stderr)
            for _ in range(40):
                if process.poll() is not None:raise RuntimeError('isolated API exited')
                try:
                    with urllib.request.urlopen('http://127.0.0.1:18803/api/health',timeout=1):break
                except OSError:time.sleep(.5)
            else:raise RuntimeError('isolated API unavailable')
            values={'vault_id':'repository-delta-graph','registry_sha256':sha(registry),'builder_sha256':bsha,'timeout_sec':1800};jid=api('workers.submit',{'job_type':'knowledge.vault_index','params':values})['job_id'];print(json.dumps({'event':'submitted','job_id':jid,'run_dir':str(run)}),flush=True);last=0
            while True:
                if process.poll() is not None:raise RuntimeError('isolated API stopped while state unknown')
                try:state=api('workers.status',{'job_id':jid,'log_limit':10})
                except (OSError,ValueError):time.sleep(2);continue
                if state.get('status') not in ('queued','running'):terminal=True;break
                if time.monotonic()-last>30:print(json.dumps({'event':'working','job_id':jid,'status':state.get('status')}),flush=True);last=time.monotonic()
                time.sleep(2)
            if state.get('status')!='succeeded' or state.get('job_id')!=jid or state.get('params')!=values:raise RuntimeError('graph job failed')
            out=private/jid/'out';coverage_file=out/'repository-delta-graph-coverage.json';coverage=json.loads(coverage_file.read_text());archive=out/'repository-delta-graph.tar.gz';artifacts=state.get('artifacts',[])
            a=[x for x in artifacts if x.get('name')=='repository-delta-graph.tar.gz'];c=[x for x in artifacts if x.get('name')=='repository-delta-graph-coverage.json']
            if len(a)!=1 or len(c)!=1 or c[0].get('sha256')!=sha(coverage_file) or sha(archive)!=coverage.get('archive_sha256') or a[0].get('sha256')!=coverage['archive_sha256'] or coverage.get('registrations_sha256')!=rsha:raise ValueError('artifact mismatch')
            acl(private/jid,True);print(json.dumps({'event':'ready','job_id':jid,'run_dir':str(run),'coverage':coverage,'artifact_bytes':archive.stat().st_size}),flush=True)
            signal=queue.Queue(maxsize=1);threading.Thread(target=lambda:signal.put(sys.stdin.readline().strip()),daemon=True).start()
            try:ack=signal.get(timeout=300)=='installed'
            except queue.Empty:ack=False
            if not ack:raise RuntimeError('graph installation not acknowledged')
            append_receipt(build_receipt('orion-control','task.repository_delta_graph','success',command_id=cid,actor='second-brain-operator',params=params,started_at=started,completed_at=utc_now(),result={'job_id':jid,'archive_sha256':coverage['archive_sha256'],'projects':coverage['projects'],'source_records':coverage['source_records']}))
    except BaseException as error:
        append_receipt(build_receipt('orion-control','task.repository_delta_graph','failed',command_id=cid,actor='second-brain-operator',params=params,started_at=started,completed_at=utc_now(),error=type(error).__name__,result={'job_id':jid,'run_dir':str(run),'terminal':terminal}));raise
    finally:
        if process and (terminal or jid is None):
            process.terminate()
            try:process.wait(timeout=10)
            except subprocess.TimeoutExpired:process.kill();process.wait(timeout=10)
        if ack and terminal:shutil.rmtree(run)

if __name__=='__main__':main()
