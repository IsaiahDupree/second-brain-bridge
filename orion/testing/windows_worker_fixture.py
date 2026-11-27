"""Exercise the prepared worker on a disposable, ACL-protected Windows fixture.

The argument must be a fresh isolated directory containing copies of the retained
worker's ``workers`` and ``shared`` packages, with the prepared knowledge
extension overlaid, plus the prepared ``build_index.py``. Never pass production
control, worker, registry, or vault directories. This creates fixture files and
receipts in the supplied directory; the caller is responsible for cleanup.
"""
import json, os, sqlite3, sys
from pathlib import Path
root=Path(sys.argv[1]).resolve()
sys.path.insert(0,str(root))
os.environ['ORION_CONTROL_HOME']=str(root/'control')
os.environ['ORION_KNOWLEDGE_JOBS_ROOT']=str(root/'private'/'jobs')
from workers import knowledge_worker
from workers.orion_workers import WorkerService, WorkerConfig
sha=knowledge_worker.sha
checker=(root/'workers'/'check_private_acl.ps1').resolve()
os.environ['ORION_KNOWLEDGE_ACL_CHECKER_SHA256']=sha(checker)
for name in ('control','private/jobs','worker','input','vault'):
    (root/name).mkdir(parents=True,exist_ok=True)
(root/'vault'/'fixture.md').write_text('Orion integration fixture: amber otter memory.',encoding='utf-8')
builder=(root/'build_index.py').resolve(); python=Path(sys.executable).resolve()
entry={'source_root':str((root/'vault').resolve()),'builder_path':str(builder),'builder_sha256':sha(builder),'python_path':str(python),'python_sha256':sha(python),'handler_sha256':sha(Path(knowledge_worker.__file__).resolve()),'acl_checker_path':str(checker),'acl_checker_sha256':sha(checker)}
registry=root/'registry.json'; registry.write_text(json.dumps({'schema_version':'1.0','vaults':{'fixture':entry}}),encoding='utf-8')
os.environ['ORION_KNOWLEDGE_INDEX_REGISTRY']=str(registry.resolve())
params={'vault_id':'fixture','registry_sha256':sha(registry),'builder_sha256':sha(builder),'timeout_sec':60}
config=WorkerConfig(home=root/'worker',input_root=root/'input',min_free_ram_gb=0,min_free_disk_gb=0,gpu_reserve_mb=0,max_cpu_percent=100)
service=WorkerService(config,start_thread=False)
service.config.min_free_disk_gb=1_000_000_000
snapshot, reasons=service._admission('cpu-heavy', 0, 'knowledge.vault_index', params)
assert snapshot['private_output_disk_free_gb'] >= 0
assert any('private output free disk' in reason for reason in reasons)
service.config.min_free_disk_gb=0
job=service.submit('knowledge.vault_index',params,'isolated-fixture',request_id='second-brain-fixture-20261127')
assert service.submit('knowledge.vault_index',params,'isolated-fixture',request_id='second-brain-fixture-20261127')['job_id']==job['job_id']
service._run(job['job_id'])
result=service._read(job['job_id'])
print(json.dumps({'status':result['status'],'error':result.get('error'),'job_id':job['job_id'],'artifacts':result.get('artifacts')},ensure_ascii=False))
if result['status'] != 'succeeded':
    print((service._job_dir(job['job_id'])/'stderr.log').read_text(encoding='utf-8',errors='replace'))
assert result['status']=='succeeded', result.get('error')
db=service._job_dir(job['job_id'])/'out'/'knowledge.sqlite'
with sqlite3.connect(db) as conn:
    assert conn.execute("SELECT count(*) FROM notes_fts WHERE notes_fts MATCH 'otter'").fetchone()[0]==1
restart=WorkerService(config,start_thread=False)
assert restart.submit('knowledge.vault_index',params,'isolated-fixture',request_id='second-brain-fixture-20261127')['job_id']==job['job_id']
os.environ.pop('ORION_KNOWLEDGE_JOBS_ROOT')
try: WorkerService(config,start_thread=False)
except RuntimeError as exc: assert 'unavailable' in str(exc)
else: raise AssertionError('missing private root not rejected')
print('PASS: fixture indexed, FTS matched, idempotency survived restart, missing root rejected')
