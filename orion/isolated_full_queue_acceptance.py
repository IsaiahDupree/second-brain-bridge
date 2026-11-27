import base64,hashlib,json,os,sys,time,tempfile,secrets,subprocess,urllib.request,urllib.error,sqlite3,contextlib,socket
from pathlib import Path
root=Path('C:/orion/releases/orion-control-plane-secondbrain-20261127-v4').resolve(strict=True)
stage=Path('C:/Users/Isaia/AppData/Local/SecondBrainOrion/private/knowledge-stage-v4').resolve(strict=True)
source=Path('C:/Users/Isaia/AppData/Local/SecondBrainOrion/vaults/research-20261127-v1').resolve(strict=True)
sys.path.insert(0,str(root))
from workers import knowledge_worker as k
with tempfile.TemporaryDirectory(prefix='queue-acceptance-',dir=stage) as d:
 base=Path(d).resolve(); home=base/'control';home.mkdir();work=base/'work';jobs=work/'jobs';jobs.mkdir(parents=True);inputs=work/'inputs';inputs.mkdir();private=base/'private';private.mkdir()
 token=secrets.token_hex(32);tokenfile=home/'token';tokenfile.write_text(token,encoding='utf8')
 builder=(root/'workers/build_index.py').resolve();checker=(root/'workers/check_private_acl.ps1').resolve();python=Path(sys.executable).resolve();handler=Path(k.__file__).resolve()
 entry={'source_root':str(source),'builder_path':str(builder),'builder_sha256':k.sha(builder),'python_path':str(python),'python_sha256':k.sha(python),'handler_sha256':k.sha(handler),'acl_checker_path':str(checker),'acl_checker_sha256':k.sha(checker),'invalid_utf8':'replace'}
 registry=base/'registry.json';registry.write_text(json.dumps({'schema_version':'1.0','vaults':{'research':entry}}),encoding='utf8')
 env=os.environ.copy();env.update({'ORION_CONTROL_HOME':str(home),'ORION_CONTROL_TOKEN_FILE':str(tokenfile),'ORION_CONTROL_BIND':'127.0.0.1','ORION_CONTROL_PORT':'18792','ORION_WORKER_HOME':str(work),'ORION_WORKER_INPUT_ROOT':str(inputs),'ORION_WORKER_MIN_FREE_DISK_GB':'100','ORION_KNOWLEDGE_JOBS_ROOT':str(private),'ORION_KNOWLEDGE_INDEX_REGISTRY':str(registry),'ORION_KNOWLEDGE_ACL_CHECKER_SHA256':k.sha(checker)})
 def api(topic,params,request_id=None):
  body={'params':params,'actor':'second-brain-isolated-acceptance'}
  if request_id:body['request_id']=request_id
  req=urllib.request.Request('http://127.0.0.1:18792/api/services/orion/'+topic,data=json.dumps(body).encode(),headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'},method='POST')
  with urllib.request.urlopen(req,timeout=30) as r:x=json.load(r)
  if not x.get('ok'):raise RuntimeError('topic failed '+topic+' '+str(x.get('error')))
  return x['result']
 with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as probe:
  probe.bind(('127.0.0.1',18792))
 with (base/'stdout.log').open('w') as out,(base/'stderr.log').open('w') as err:
  proc=subprocess.Popen([sys.executable,str(root/'control-api/orion_control_api.py')],cwd=root,env=env,stdout=out,stderr=err)
  try:
   for _ in range(40):
    if proc.poll() is not None:raise RuntimeError('test API exited')
    try:
     with urllib.request.urlopen('http://127.0.0.1:18792/api/health',timeout=1) as r: health=json.load(r)
     break
    except OSError:time.sleep(.5)
   else:raise RuntimeError('test API did not start')
   params={'vault_id':'research','registry_sha256':k.sha(registry),'builder_sha256':k.sha(builder),'timeout_sec':90}
   job=api('workers.submit',{'job_type':'knowledge.vault_index','params':params},'second-brain-queue-acceptance-v4-research')
   jid=job['job_id']
   for _ in range(80):
    state=api('workers.status',{'job_id':jid,'log_limit':100})
    if state['status'] not in ('queued','running'):break
    time.sleep(1)
   if state['status']!='succeeded':raise RuntimeError('queue job status '+state['status']+' error '+str(state.get('error')))
   artifact=api('workers.artifacts',{'job_id':jid,'fetch':'knowledge.sqlite'})
   content=base64.b64decode(artifact['fetch']['base64'],validate=True)
   if hashlib.sha256(content).hexdigest()!=artifact['fetch']['sha256']:raise RuntimeError('artifact hash mismatch')
   temp=base/'retrieved.sqlite';temp.write_bytes(content)
   with contextlib.closing(sqlite3.connect(temp)) as db:
    integrity=db.execute('PRAGMA integrity_check').fetchone()[0]
    n=db.execute('SELECT count(*) FROM notes_fts WHERE notes_fts MATCH ?',('Home',)).fetchone()[0]
   if integrity!='ok' or n<1:raise RuntimeError('artifact search failed')
   with contextlib.closing(sqlite3.connect(temp)) as db:
    meta=dict(db.execute('select key,value from metadata').fetchall())
    lossy=db.execute("select count(*) from notes where encoding='utf8_replacement'").fetchone()[0]
   if meta['note_count']!='181' or lossy!=2:raise RuntimeError('unexpected full-vault coverage')
   if meta['manifest_sha256']!='b56a6a62793d8b49b5781b96081b35f54cf71716aab9ee2d0e0916de0b789932':raise RuntimeError('staged note manifest changed')
   print(json.dumps({'health':health.get('ok'),'job_status':state['status'],'artifact_hash_verified':True,'fts_matches':n,'notes':int(meta['note_count']),'lossy_notes':lossy,'private_job_root':str(private) in artifact['artifact_root'],'deployed':False}))
  finally:
   proc.terminate()
   try:proc.wait(timeout=10)
   except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=10)
