#!/usr/bin/env python3
"""Index a checked private Claude Code stage in an isolated Orion queue."""
import hashlib,json,os,queue,re,shutil,socket,sqlite3,subprocess,sys,tempfile,threading,time,urllib.request,uuid
from pathlib import Path

OLD=Path('C:/orion/releases/orion-control-plane-everreach-native-20261127')
PRIVATE=Path('C:/Users/Isaia/AppData/Local/SecondBrainOrion/private')
CHECKER_SHA='89d3f3eb1fc188b8f0458abf73a9546ba6451e1e24f9de27f091762a5738ff5a'

def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()

def main():
    if sys.platform!='win32' or len(sys.argv)!=8:raise ValueError('invalid task arguments')
    name,inventory_path,inventory_sha,builder_path,builder_sha,token_path,mode=sys.argv[1:]
    if not re.fullmatch(r'claude-mac-[a-f0-9]{16}',name) or any(not re.fullmatch(r'[a-f0-9]{64}',x) for x in (inventory_sha,builder_sha)) or mode not in ('fixture','live'):raise ValueError('invalid task identity')
    old=OLD.resolve(strict=True);parent=(PRIVATE/'knowledge-stage-v4').resolve(strict=True);store=(PRIVATE/'claude-indexing-20261127').resolve(strict=True)
    source=store/name;inventory=Path(inventory_path).resolve(strict=True);builder=Path(builder_path).resolve(strict=True);token=Path(token_path).resolve(strict=True);checker=old/'workers/check_private_acl.ps1'
    if source.resolve(strict=True)!=source or source.is_symlink() or sha(checker)!=CHECKER_SHA or sha(inventory)!=inventory_sha or sha(builder)!=builder_sha:raise ValueError('input pin mismatch')
    def acl(path,recurse=False):
        shell=Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe';args=[str(shell),'-NoProfile','-NonInteractive','-File',str(checker),'-Path',str(path)]
        if recurse:args.append('-Recurse')
        if json.loads(subprocess.run(args,capture_output=True,text=True,timeout=180,check=True).stdout).get('private_allowlist_pass') is not True:raise ValueError('private ACL rejected')
    for path in (parent,store,source,inventory,builder,token):acl(path,recurse=path==source)
    expected=json.loads(inventory.read_text(encoding='utf8'))
    if not isinstance(expected,dict) or not expected or len(expected)>5000 or any(not isinstance(k,str) or not re.fullmatch(r'[A-Za-z0-9._/-]+',k) or '..' in k.split('/') or type(v)!=int or v<0 for k,v in expected.items()):raise ValueError('invalid inventory')
    actual={}
    for base,dirs,files in os.walk(source,followlinks=False):
        for n in dirs+files:
            p=Path(base)/n;s=p.lstat()
            if p.is_symlink() or getattr(s,'st_file_attributes',0)&0x400:raise ValueError('stage contains link')
        for n in files:
            p=Path(base)/n;actual[p.relative_to(source).as_posix()]=p.stat().st_size
    if actual!=expected:raise ValueError('staged inventory changed')
    if token.stat().st_size!=64 or not re.fullmatch(r'[a-f0-9]{64}',token.read_text('ascii')):raise ValueError('invalid token')
    os.environ['ORION_CONTROL_HOME']='C:/orion/control';sys.path.insert(0,str(old))
    from shared.receipt import append_receipt,build_receipt,utc_now
    cid='cmd_'+uuid.uuid4().hex;started=utc_now();params={'stage':name,'inventory_sha256':inventory_sha,'builder_sha256':builder_sha,'fixture':mode=='fixture'}
    append_receipt(build_receipt('orion-control','task.claude_session_refresh','running',command_id=cid,actor='second-brain-operator',params=params,started_at=started))
    run=Path(tempfile.mkdtemp(prefix='claude-refresh-',dir=parent)).resolve();process=None;terminal=False;ack=False;jid=None
    try:
        acl(run);root=run/'runtime';root.mkdir()
        for n in ('control-api','workers','shared','modeling','host-agent'):shutil.copytree(old/n,root/n,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        home=run/'control';home.mkdir();work=run/'work';(work/'jobs').mkdir(parents=True);(work/'inputs').mkdir();private=run/'private';private.mkdir()
        api_token=token.read_text('ascii');tokenfile=home/'token';tokenfile.write_text(api_token,encoding='ascii')
        checker_copy=root/'workers/check_private_acl.ps1';python=Path(sys.executable).resolve(strict=True);handler=root/'workers/knowledge_worker.py';registry=run/'registry.json'
        entry={'source_root':str(source),'builder_path':str(builder),'builder_sha256':builder_sha,'python_path':str(python),'python_sha256':sha(python),'handler_sha256':sha(handler),'acl_checker_path':str(checker_copy),'acl_checker_sha256':sha(checker_copy)}
        registry.write_text(json.dumps({'schema_version':'1.0','vaults':{'claude-code-mac':entry}}),encoding='utf8');acl(run,True)
        env=os.environ.copy();env.pop('ORION_CONTROL_TOKEN',None)
        env.update({'ORION_CONTROL_HOME':str(home),'ORION_CONTROL_TOKEN_FILE':str(tokenfile),'ORION_CONTROL_BIND':'127.0.0.1','ORION_CONTROL_PORT':'18802','ORION_WORKER_HOME':str(work),'ORION_WORKER_INPUT_ROOT':str(work/'inputs'),'ORION_WORKER_MIN_FREE_DISK_GB':'100','ORION_KNOWLEDGE_JOBS_ROOT':str(private),'ORION_KNOWLEDGE_INDEX_REGISTRY':str(registry),'ORION_KNOWLEDGE_ACL_CHECKER_SHA256':sha(checker_copy)})
        def api(topic,values):
            req=urllib.request.Request('http://127.0.0.1:18802/api/services/orion/'+topic,data=json.dumps({'params':values,'actor':'claude-session-refresh'}).encode(),headers={'Authorization':'Bearer '+api_token,'Content-Type':'application/json'},method='POST')
            with urllib.request.urlopen(req,timeout=30) as response:data=json.load(response)
            if data.get('ok') is not True:raise RuntimeError('worker request failed')
            return data['result']
        with socket.socket() as probe:probe.bind(('127.0.0.1',18802))
        with (run/'stdout.log').open('w') as stdout,(run/'stderr.log').open('w') as stderr:
            process=subprocess.Popen([sys.executable,str(root/'control-api/orion_control_api.py')],cwd=root,env=env,stdout=stdout,stderr=stderr)
            for _ in range(40):
                if process.poll() is not None:raise RuntimeError('isolated API exited')
                try:
                    with urllib.request.urlopen('http://127.0.0.1:18802/api/health',timeout=1):break
                except OSError:time.sleep(.5)
            else:raise RuntimeError('isolated API unavailable')
            values={'vault_id':'claude-code-mac','registry_sha256':sha(registry),'builder_sha256':builder_sha,'timeout_sec':1800}
            jid=api('workers.submit',{'job_type':'knowledge.vault_index','params':values})['job_id'];print(json.dumps({'event':'submitted','job_id':jid,'run_dir':str(run)}),flush=True)
            last=0
            while True:
                if process.poll() is not None:raise RuntimeError('isolated API stopped while state unknown')
                try:state=api('workers.status',{'job_id':jid,'log_limit':10})
                except (OSError,ValueError):time.sleep(2);continue
                if state.get('status') not in ('queued','running'):terminal=True;break
                if time.monotonic()-last>30:print(json.dumps({'event':'working','job_id':jid,'status':state.get('status')}),flush=True);last=time.monotonic()
                time.sleep(2)
            if state.get('status')!='succeeded' or state.get('job_id')!=jid or state.get('params')!=values:raise RuntimeError('Claude index job failed')
            out=private/jid/'out';index=out/'knowledge.sqlite';coverage_path=out/'claude-coverage.json';coverage=json.loads(coverage_path.read_text())
            artifacts=state.get('artifacts',[]);idx=[x for x in artifacts if x.get('name')=='knowledge.sqlite'];cov=[x for x in artifacts if x.get('name')=='claude-coverage.json']
            if len(idx)!=1 or len(cov)!=1 or sha(index)!=idx[0].get('sha256') or sha(coverage_path)!=cov[0].get('sha256') or coverage.get('source_id')!='claude-code-mac' or coverage.get('hosted_claude_chats') is not False:raise ValueError('artifact mismatch')
            counts=coverage.get('counts',{})
            if counts.get('discovered')!=len(expected) or counts.get('indexed',0)+counts.get('skipped',0)!=len(expected) or counts.get('skipped_links')!=0:raise ValueError('coverage mismatch')
            db=sqlite3.connect(index.as_uri()+'?mode=ro',uri=True)
            try:
                meta=dict(db.execute('SELECT key,value FROM metadata'));count=db.execute('SELECT count(*) FROM notes').fetchone()[0]
                if db.execute('PRAGMA quick_check').fetchone()!=('ok',) or meta.get('source_id')!='claude-code-mac' or int(meta['note_count'])!=count or count!=counts['parts']:raise ValueError('index integrity mismatch')
                sample=db.execute('SELECT rel FROM notes ORDER BY rel LIMIT 1').fetchone()[0]
            finally:db.close()
            acl(private/jid,True)
            print(json.dumps({'event':'ready','job_id':jid,'run_dir':str(run),'registry_sha256':values['registry_sha256'],'builder_sha256':builder_sha,'index_sha256':idx[0]['sha256'],'index_bytes':idx[0]['bytes'],'coverage':coverage,'indexed_at':meta['indexed_at'],'sample_id':sample[:-3]}),flush=True)
            signal=queue.Queue(maxsize=1);threading.Thread(target=lambda:signal.put(sys.stdin.readline().strip()),daemon=True).start()
            try:ack=signal.get(timeout=300)=='registered'
            except queue.Empty:ack=False
            if not ack:raise RuntimeError('registration not acknowledged')
            append_receipt(build_receipt('orion-control','task.claude_session_refresh','success',command_id=cid,actor='second-brain-operator',params=params,started_at=started,completed_at=utc_now(),result={'job_id':jid,'index_sha256':idx[0]['sha256'],'counts':counts}))
    except BaseException as error:
        append_receipt(build_receipt('orion-control','task.claude_session_refresh','failed',command_id=cid,actor='second-brain-operator',params=params,started_at=started,completed_at=utc_now(),error=type(error).__name__,result={'job_id':jid,'run_dir':str(run),'terminal':terminal}))
        raise
    finally:
        if process and (terminal or jid is None):
            process.terminate()
            try:process.wait(timeout=10)
            except subprocess.TimeoutExpired:process.kill();process.wait(timeout=10)
        if ack and terminal:shutil.rmtree(run)

if __name__=='__main__':main()
