#!/usr/bin/env python3
"""Build a compact engineering-book graph in an isolated typed Orion queue."""
import hashlib,json,os,queue,re,shutil,socket,subprocess,sys,tempfile,threading,time,urllib.request,uuid
from pathlib import Path

OLD=Path('C:/orion/releases/orion-control-plane-everreach-native-20261127')
PRIVATE=Path('C:/Users/Isaia/AppData/Local/SecondBrainOrion/private')
CHECKER_SHA='89d3f3eb1fc188b8f0458abf73a9546ba6451e1e24f9de27f091762a5738ff5a'


def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for data in iter(lambda:f.read(1024*1024),b''):h.update(data)
    return h.hexdigest()


def main():
    if sys.platform!='win32' or len(sys.argv)!=10:raise ValueError('invalid task arguments')
    job,index_sha,manifest_sha,coverage_sha=sys.argv[1:5];links=Path(sys.argv[5]).resolve(strict=True);links_sha=sys.argv[6]
    builder=Path(sys.argv[7]).resolve(strict=True);builder_sha=sys.argv[8];token=Path(sys.argv[9]).resolve(strict=True)
    if not re.fullmatch(r'wrk_[a-f0-9]{32}',job) or any(not re.fullmatch(r'[a-f0-9]{64}',x) for x in (index_sha,manifest_sha,coverage_sha,links_sha,builder_sha)):raise ValueError('invalid task pins')
    old=OLD.resolve(strict=True);parent=(PRIVATE/'knowledge-stage-v4').resolve(strict=True);store=(PRIVATE/'claude-indexing-20261127').resolve(strict=True)
    bookdir=store/('engineering-book-index-'+job);checker=old/'workers/check_private_acl.ps1'
    for path in (bookdir,bookdir/'knowledge.sqlite',bookdir/'manifest.json',bookdir/'coverage.json'):
        info=path.lstat()
        if path.resolve(strict=True)!=path or path.is_symlink() or getattr(info,'st_file_attributes',0)&0x400:raise ValueError('unsafe book artifact')
    if sha(checker)!=CHECKER_SHA or sha(bookdir/'knowledge.sqlite')!=index_sha or sha(bookdir/'manifest.json')!=manifest_sha or sha(bookdir/'coverage.json')!=coverage_sha or sha(links)!=links_sha or sha(builder)!=builder_sha:raise ValueError('task input pin mismatch')
    def acl(path,recurse=False):
        shell=Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe';args=[str(shell),'-NoProfile','-NonInteractive','-File',str(checker),'-Path',str(path)]
        if recurse:args.append('-Recurse')
        result=subprocess.run(args,capture_output=True,text=True,timeout=180,check=True)
        if json.loads(result.stdout).get('private_allowlist_pass') is not True:raise ValueError('private ACL rejected')
    for path in (parent,store,bookdir,bookdir/'knowledge.sqlite',bookdir/'manifest.json',bookdir/'coverage.json',links,builder,token):acl(path)
    if token.stat().st_size!=64 or not re.fullmatch(r'[a-f0-9]{64}',token.read_text('ascii')):raise ValueError('invalid token')
    os.environ['ORION_CONTROL_HOME']='C:/orion/control';sys.path.insert(0,str(old))
    from shared.receipt import append_receipt,build_receipt,utc_now
    cid='cmd_'+uuid.uuid4().hex;started=utc_now();params={'book_job':job,'index_sha256':index_sha,'builder_sha256':builder_sha}
    append_receipt(build_receipt('orion-control','task.engineering_book_graph','running',command_id=cid,actor='second-brain-operator',params=params,started_at=started))
    run=Path(tempfile.mkdtemp(prefix='book-graph-',dir=parent)).resolve();process=None;terminal=False;ack=False;jid=None
    try:
        acl(run);root=run/'runtime';root.mkdir()
        for name in ('control-api','workers','shared','modeling','host-agent'):shutil.copytree(old/name,root/name,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        home=run/'control';home.mkdir();work=run/'work';(work/'jobs').mkdir(parents=True);(work/'inputs').mkdir();private=run/'private';private.mkdir();source=run/'source';source.mkdir()
        for src,name,digest in [(bookdir/'knowledge.sqlite','books.sqlite',index_sha),(bookdir/'manifest.json','manifest.json',manifest_sha),
                                (bookdir/'coverage.json','coverage.json',coverage_sha),(links,'candidate-links.json',links_sha)]:
            shutil.copyfile(src,source/name)
            if sha(source/name)!=digest:raise ValueError('staged graph input changed')
        api_token=token.read_text('ascii');tokenfile=home/'token';tokenfile.write_text(api_token,encoding='ascii')
        copied_checker=root/'workers/check_private_acl.ps1';python=Path(sys.executable).resolve(strict=True);handler=root/'workers/knowledge_worker.py';registry=run/'registry.json'
        entry={'source_root':str(source),'builder_path':str(builder),'builder_sha256':builder_sha,'python_path':str(python),'python_sha256':sha(python),
               'handler_sha256':sha(handler),'acl_checker_path':str(copied_checker),'acl_checker_sha256':sha(copied_checker)}
        registry.write_text(json.dumps({'schema_version':'1.0','vaults':{'engineering-book-graph':entry}}),encoding='utf8');acl(run,True)
        env=os.environ.copy();env.pop('ORION_CONTROL_TOKEN',None)
        env.update({'ORION_CONTROL_HOME':str(home),'ORION_CONTROL_TOKEN_FILE':str(tokenfile),'ORION_CONTROL_BIND':'127.0.0.1','ORION_CONTROL_PORT':'18799',
                    'ORION_WORKER_HOME':str(work),'ORION_WORKER_INPUT_ROOT':str(work/'inputs'),'ORION_WORKER_MIN_FREE_DISK_GB':'100',
                    'ORION_KNOWLEDGE_JOBS_ROOT':str(private),'ORION_KNOWLEDGE_INDEX_REGISTRY':str(registry),'ORION_KNOWLEDGE_ACL_CHECKER_SHA256':sha(copied_checker)})
        def api(topic,values):
            req=urllib.request.Request('http://127.0.0.1:18799/api/services/orion/'+topic,data=json.dumps({'params':values,'actor':'engineering-book-graph-task'}).encode(),headers={'Authorization':'Bearer '+api_token,'Content-Type':'application/json'},method='POST')
            with urllib.request.urlopen(req,timeout=30) as response:data=json.load(response)
            if data.get('ok') is not True:raise RuntimeError('worker request failed')
            return data['result']
        with socket.socket() as probe:probe.bind(('127.0.0.1',18799))
        with (run/'stdout.log').open('w') as stdout,(run/'stderr.log').open('w') as stderr:
            process=subprocess.Popen([sys.executable,str(root/'control-api/orion_control_api.py')],cwd=root,env=env,stdout=stdout,stderr=stderr)
            for _ in range(40):
                if process.poll() is not None:raise RuntimeError('isolated API exited')
                try:
                    with urllib.request.urlopen('http://127.0.0.1:18799/api/health',timeout=1):break
                except OSError:time.sleep(.5)
            else:raise RuntimeError('isolated API unavailable')
            values={'vault_id':'engineering-book-graph','registry_sha256':sha(registry),'builder_sha256':builder_sha,'timeout_sec':900}
            jid=api('workers.submit',{'job_type':'knowledge.vault_index','params':values})['job_id'];print(json.dumps({'event':'submitted','job_id':jid,'run_dir':str(run)}),flush=True)
            last=0
            while True:
                if process.poll() is not None:raise RuntimeError('isolated API stopped while state unknown')
                try:state=api('workers.status',{'job_id':jid,'log_limit':10})
                except (OSError,ValueError):time.sleep(2);continue
                if state.get('status') not in ('queued','running'):terminal=True;break
                if time.monotonic()-last>30:print(json.dumps({'event':'working','job_id':jid,'status':state.get('status')}),flush=True);last=time.monotonic()
                time.sleep(2)
            if state.get('status')!='succeeded' or state.get('job_id')!=jid or state.get('params')!=values:raise RuntimeError('book graph job failed')
            out=private/jid/'out';coverage=json.loads((out/'engineering-book-graph-coverage.json').read_text());archive=out/'engineering-book-graph.tar.gz'
            artifacts=[x for x in state.get('artifacts',[]) if x.get('name')=='engineering-book-graph.tar.gz'];receipts=[x for x in state.get('artifacts',[]) if x.get('name')=='engineering-book-graph-coverage.json']
            if len(artifacts)!=1 or len(receipts)!=1 or receipts[0].get('sha256')!=sha(out/'engineering-book-graph-coverage.json') or sha(archive)!=coverage.get('archive_sha256') or artifacts[0].get('sha256')!=coverage['archive_sha256'] or coverage.get('index_sha256')!=index_sha or coverage.get('manifest_sha256')!=manifest_sha:raise ValueError('graph artifact mismatch')
            acl(private/jid,True)
            print(json.dumps({'event':'ready','job_id':jid,'run_dir':str(run),'coverage':coverage,'artifact_bytes':archive.stat().st_size}),flush=True)
            signal=queue.Queue(maxsize=1);threading.Thread(target=lambda:signal.put(sys.stdin.readline().strip()),daemon=True).start()
            try:ack=signal.get(timeout=300)=='installed'
            except queue.Empty:ack=False
            if not ack:raise RuntimeError('book graph installation not acknowledged')
            append_receipt(build_receipt('orion-control','task.engineering_book_graph','success',command_id=cid,actor='second-brain-operator',params=params,started_at=started,completed_at=utc_now(),result={'job_id':jid,'archive_sha256':coverage['archive_sha256'],'documents':coverage['documents'],'page_links':coverage['page_links']}))
    except BaseException as error:
        append_receipt(build_receipt('orion-control','task.engineering_book_graph','failed',command_id=cid,actor='second-brain-operator',params=params,started_at=started,completed_at=utc_now(),error=type(error).__name__,result={'job_id':jid,'run_dir':str(run),'terminal':terminal}))
        raise
    finally:
        if process and (terminal or jid is None):
            process.terminate()
            try:process.wait(timeout=10)
            except subprocess.TimeoutExpired:process.kill();process.wait(timeout=10)
        if ack and terminal:shutil.rmtree(run)


if __name__=='__main__':main()
