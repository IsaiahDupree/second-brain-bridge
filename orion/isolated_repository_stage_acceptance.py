"""Exercise the prepared repository-stage worker in a disposable Orion queue.

Only a tiny newly created fixture is staged. The live control API and its job
queue are not modified. Run on Orion Windows under the owner's private root.
"""
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def linux_path(path):
    p = PureWindowsPath(str(path))
    if not p.is_absolute() or p.drive.upper() != 'C:': raise ValueError('fixture must be on C drive')
    return '/mnt/c/' + '/'.join(p.parts[1:])


def main():
    if sys.platform != 'win32': raise RuntimeError('run only on Orion Windows')
    if len(sys.argv) != 3: raise ValueError('expected extension directory and verifier')
    ext, verifier = (Path(x).resolve(strict=True) for x in sys.argv[1:])
    old = Path('C:/orion/releases/orion-control-plane-everreach-native-20261127').resolve(strict=True)
    private_parent = Path('C:/Users/Isaia/AppData/Local/SecondBrainOrion/private/knowledge-stage-v4').resolve(strict=True)
    bundle = Path('C:/Users/Isaia/AppData/Local/SecondBrainOrion/private/claude-indexing-20261127/repository-stage-85fa3d3b731e.pyz').resolve(strict=True)
    expected = json.loads((ext / 'manifest.json').read_text())
    if expected.get('deployed') is not False or expected.get('job_type') != 'knowledge.repository_stage': raise ValueError('invalid prepared extension')
    if digest(old / 'workers/orion_workers.py') != expected['input_worker_sha256'] or digest(old / 'shared/orion-worker-job.schema.json') != expected['input_schema_sha256']:
        raise ValueError('retained runtime differs from prepared extension')
    for name, sha in expected['files'].items():
        if name not in ('orion_workers.py','orion-worker-job.schema.json','repository_stage_worker.py') or digest(ext / name) != sha:
            raise ValueError('extension pin mismatch')
    if digest(bundle) != '85fa3d3b731e182f07b7cf130d914e47ca4472a2c2d3e8e02c69c16785fda7a4': raise ValueError('stager bundle pin mismatch')
    checker = old / 'workers/check_private_acl.ps1'
    if digest(checker) != '89d3f3eb1fc188b8f0458abf73a9546ba6451e1e24f9de27f091762a5738ff5a': raise ValueError('ACL checker pin mismatch')

    def acl(path, recursive=False):
        ps = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
        command = [str(ps), '-NoProfile', '-NonInteractive', '-File', str(checker), '-Path', str(path)]
        if recursive: command.append('-Recurse')
        result = subprocess.run(command, capture_output=True, text=True, timeout=180, check=True)
        if json.loads(result.stdout).get('private_allowlist_pass') is not True: raise RuntimeError('fixture ACL rejected')

    acl(private_parent); acl(ext, True); acl(bundle); acl(verifier)
    with tempfile.TemporaryDirectory(prefix='repository-stage-acceptance-', dir=private_parent) as temp:
        base = Path(temp).resolve(); acl(base)
        root = base / 'runtime'; root.mkdir()
        for name in ('control-api', 'workers', 'shared', 'modeling', 'host-agent'):
            shutil.copytree(old / name, root / name, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        for source, dest in [('orion_workers.py','workers/orion_workers.py'),
                             ('orion-worker-job.schema.json','shared/orion-worker-job.schema.json'),
                             ('repository_stage_worker.py','workers/repository_stage_worker.py')]:
            shutil.copy2(ext / source, root / dest)
            if digest(root / dest) != expected['files'][source]: raise ValueError('copy changed')
        source = base / 'fixture-source'; project = source / 'Project'; project.mkdir(parents=True)
        (project / 'README.md').write_text('# Orion bounded fixture\n', encoding='utf8')
        (project / 'secret.txt').write_text('excluded name\n', encoding='utf8')
        home = base / 'control'; home.mkdir(); work = base / 'work'; (work / 'jobs').mkdir(parents=True); (work / 'inputs').mkdir()
        private = base / 'private'; private.mkdir()
        tokenfile = home / 'token'; token = secrets.token_hex(32); tokenfile.write_text(token, encoding='utf8')
        new_checker = root / 'workers/check_private_acl.ps1'
        entry = {'source_root':str(source), 'bundle_path':str(bundle), 'bundle_sha256':digest(bundle),
                 'handler_sha256':digest(root / 'workers/repository_stage_worker.py'),
                 'acl_checker_path':str(new_checker), 'acl_checker_sha256':digest(new_checker)}
        registry = base / 'registry.json'; registry.write_text(json.dumps({'schema_version':'1.0','repository_sets':{'fixture':entry}}), encoding='utf8')
        acl(base, True)
        env = os.environ.copy(); env.pop('ORION_CONTROL_TOKEN', None)
        env.update({'ORION_CONTROL_HOME':str(home),'ORION_CONTROL_TOKEN_FILE':str(tokenfile),
            'ORION_CONTROL_BIND':'127.0.0.1','ORION_CONTROL_PORT':'18794','ORION_WORKER_HOME':str(work),
            'ORION_WORKER_INPUT_ROOT':str(work / 'inputs'),'ORION_WORKER_MIN_FREE_DISK_GB':'100',
            'ORION_KNOWLEDGE_JOBS_ROOT':str(private),'ORION_REPOSITORY_STAGE_REGISTRY':str(registry),
            'ORION_KNOWLEDGE_ACL_CHECKER_SHA256':digest(new_checker)})
        def api(topic, params, request_id=None):
            body = {'params':params, 'actor':'repository-stage-isolated-acceptance'}
            if request_id: body['request_id'] = request_id
            req = urllib.request.Request('http://127.0.0.1:18794/api/services/orion/'+topic, data=json.dumps(body).encode(),
                                         headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'}, method='POST')
            with urllib.request.urlopen(req, timeout=30) as response: result = json.load(response)
            if not result.get('ok'): raise RuntimeError('topic failed: ' + topic)
            return result['result']
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe: probe.bind(('127.0.0.1',18794))
        with (base/'stdout.log').open('w') as stdout, (base/'stderr.log').open('w') as stderr:
            process = subprocess.Popen([sys.executable,str(root/'control-api/orion_control_api.py')],cwd=root,env=env,stdout=stdout,stderr=stderr)
            try:
                for _ in range(40):
                    if process.poll() is not None: raise RuntimeError('isolated API exited')
                    try:
                        with urllib.request.urlopen('http://127.0.0.1:18794/api/health',timeout=1): break
                    except OSError: time.sleep(.5)
                else: raise RuntimeError('isolated API failed to start')
                params={'repository_set_id':'fixture','registry_sha256':digest(registry),'bundle_sha256':digest(bundle),'start':0,'max_projects':1,'timeout_sec':90}
                job=api('workers.submit',{'job_type':'knowledge.repository_stage','params':params},'repository-stage-fixture-v1')
                jid=job['job_id']
                for _ in range(100):
                    status=api('workers.status',{'job_id':jid,'log_limit':100})
                    if status['status'] not in ('queued','running'): break
                    time.sleep(1)
                if status['status'] != 'succeeded': raise RuntimeError('isolated job failed: '+json.dumps({'status':status.get('status'),'error':status.get('error'),'stderr_tail':status.get('stderr_tail')}))
                staged = private / jid / 'out/repository-stage'
                manifest = json.loads((staged/'manifest.json').read_text())
                if manifest.get('counts',{}).get('included_files') != 1 or manifest.get('counts',{}).get('excluded_sensitive_name') != 1: raise ValueError('unexpected fixture selection')
                acl(private / jid, True)
                wsl = Path(os.environ['SystemRoot']) / 'System32/wsl.exe'
                verify = subprocess.run([str(wsl),'-d','Ubuntu','-u','root','--','python3',linux_path(verifier),
                    '--source',linux_path(source),'--staged',linux_path(staged),'--manifest-sha256',digest(staged/'manifest.json')],capture_output=True,text=True,timeout=60,check=True)
                checked=json.loads(verify.stdout)
                if checked.get('verified') is not True or checked.get('verified_files') != 1: raise ValueError('independent fixture verification failed')
                replay=api('workers.submit',{'job_type':'knowledge.repository_stage','params':params},'repository-stage-fixture-v1')
                if replay.get('job_id') != jid: raise ValueError('same request created a second job')
                try:
                    api('workers.submit',{'job_type':'knowledge.repository_stage','params':{**params,'max_projects':2}},'repository-stage-fixture-v1')
                except urllib.error.HTTPError as error:
                    if error.code not in (400,409,500): raise
                    detail=json.loads(error.read().decode('utf8'))
                    if 'request_id is already linked to a different worker request' not in str(detail.get('error','')):
                        raise ValueError('request conflict failed for an unrelated reason')
                else: raise ValueError('different parameters reused a request ID')
                # Restart only this disposable API after its fixture job has
                # completed. This checks retained terminal-state recovery; it
                # does not claim recovery of a job interrupted while running.
                process.terminate(); process.wait(timeout=10)
                process=subprocess.Popen([sys.executable,str(root/'control-api/orion_control_api.py')],cwd=root,env=env,stdout=stdout,stderr=stderr)
                for _ in range(40):
                    if process.poll() is not None: raise RuntimeError('restarted isolated API exited')
                    try:
                        with urllib.request.urlopen('http://127.0.0.1:18794/api/health',timeout=1): break
                    except OSError: time.sleep(.5)
                else: raise RuntimeError('isolated API failed to restart')
                restored=api('workers.status',{'job_id':jid,'log_limit':100})
                if restored.get('status') != 'succeeded' or digest(staged/'manifest.json') != checked['manifest_sha256']:
                    raise ValueError('completed private job did not survive restart')
                replay_after=api('workers.submit',{'job_type':'knowledge.repository_stage','params':params},'repository-stage-fixture-v1')
                if replay_after.get('job_id') != jid: raise ValueError('request identity not recovered')
                print(json.dumps({'isolated':True,'job_type':params and 'knowledge.repository_stage','status':status['status'],
                    'files':checked['verified_files'],'sensitive_name_skipped':1,'private_acl_verified':True,
                    'manifest_sha256':checked['manifest_sha256'],'same_request_reused':True,'different_request_rejected':True,
                    'completed_job_recovered':True,'request_identity_recovered':True,'production_deployed':False}),flush=True)
            finally:
                process.terminate()
                try: process.wait(timeout=10)
                except subprocess.TimeoutExpired: process.kill(); process.wait(timeout=10)


if __name__ == '__main__': main()
