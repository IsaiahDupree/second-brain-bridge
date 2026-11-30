#!/usr/bin/env python3
"""Register one verified Orion recovered shard with explicit partial coverage."""
import argparse
import json
import os
from pathlib import Path
import re
import tempfile

from import_orion_snapshot import call, private_dir
from register_orion_repository_batch import BASE, WINDOWS, CHECKER, CHECKER_HASH, JOB, HEX, completed, powershell

RECOVERY_BUNDLE = 'recover-repository-stage-267ab3f3.pyz'
PLANNER = 'plan-recovered-shards-5d8c9410.py'
BUILDER = 'build-recovered-shard-0f8a6040.pyz'
BATCH_BUILDER = 'build-recovered-shards-ff048a00.pyz'
QUERY = 'repository-query-6020bfd49c98.pyz'
RECOVERY_HASH = '267ab3f3c49f01bcc52b5034b4809f8013f7205823ba01007e0ed49549d95c56'
PLANNER_HASH = '5d8c9410d67d5d5974383797161f9ee2699ed043ce65930bc020e9e75ee9cd24'
BUILDER_HASH = '0f8a604057cdfc1fda812b5506493297aec39b63d270fbdef924cd21ffea8686'
BATCH_BUILDER_HASH = 'ff048a00074f8a695438e3ae110bbe679bd1e0eeb692f3b29217af822e973e93'
QUERY_HASH = '6020bfd49c981fdc1c7ab68aa7bcba08ab722e2e530eed952d78236382ca52af'
COVERAGE = 'recovered_partial_interrupted_repository_stage'


def options(command, executable):
    if not isinstance(command, list) or len(command) < 4 or command[:2] != ['python3', BASE + executable] or len(command[2:]) % 2:
        raise ValueError('unexpected job command')
    result = {}
    for key, value in zip(command[2::2], command[3::2]):
        if not isinstance(key, str) or not key.startswith('--') or key in result or not isinstance(value, str):
            raise ValueError('invalid job arguments')
        result[key] = value
    return result


def register(batch, build_job, plan_job, recovery_job, stage_job):
    if type(batch) is not int or not 66000 <= batch < 66040 or any(not JOB.fullmatch(x or '') for x in (build_job, plan_job, recovery_job, stage_job)):
        raise ValueError('invalid shard or job identity')
    failed = call('agents.status', {'job_id': stage_job})
    expected_stage = ['python3', BASE+'repository-stage-8e7a05f7aee2.pyz', '--source', '/mnt/c/Users/Isaia/Documents/Coding',
                      '--destination', BASE+'repository-batch66-8e7a05f7', '--start', '66', '--max-projects', '25']
    if (failed.get('job_id') != stage_job or failed.get('status') != 'failed' or failed.get('exit_code') != 1 or
            failed.get('command') != expected_stage or 'TimeoutError: staging timed out' not in failed.get('stderr_tail', '')):
        raise ValueError('original interrupted stage was not verified')
    rec_state, rec = completed(recovery_job)
    rec_args = options(rec_state.get('command'), RECOVERY_BUNDLE)
    rec_required = {'--source': '/mnt/c/Users/Isaia/Documents/Coding', '--stage': BASE+'repository-batch66-8e7a05f7',
                    '--journal': BASE+'recovered-batch66-20261129.sqlite', '--start':'66', '--max-projects':'25',
                    '--stage-job':stage_job}
    if (any(rec_args.get(k) != v for k, v in rec_required.items()) or
            set(rec_args) != set(rec_required) | {'--inventory-sha256','--max-new-items','--seconds'} or
            not HEX.fullmatch(rec_args.get('--inventory-sha256', '')) or rec.get('status') != 'verified_partial_snapshot' or
            rec.get('stage_job') != stage_job or rec.get('verified_files') != rec.get('staged_files') or
            type(rec.get('verified_files')) is not int or not 1 <= rec['verified_files'] <= 50000):
        raise ValueError('recovery completion was not verified')
    inventory = rec_args['--inventory-sha256']
    plan_state, plan = completed(plan_job)
    plan_args = options(plan_state.get('command'), PLANNER)
    if (set(plan_args) != {'--journal','--journal-sha256','--output','--stage-job','--inventory-sha256','--batch-base'} or
            plan_args['--journal'] != rec_required['--journal'] or plan_args['--output'] != BASE+'recovered-batch66-shard-plan-20261129.json' or
            plan_args['--stage-job'] != stage_job or plan_args['--inventory-sha256'] != inventory or plan_args['--batch-base'] != '66000' or
            not HEX.fullmatch(plan_args['--journal-sha256']) or not HEX.fullmatch(plan.get('plan_sha256', '')) or
            plan.get('files') != rec['verified_files'] or type(plan.get('shards')) is not int or not 1 <= plan['shards'] <= 40 or
            not 66000 <= batch < 66000 + plan['shards'] or plan.get('coverage') != 'interrupted_partial_stage_not_complete_project_coverage'):
        raise ValueError('recovery plan was not verified')
    build_state = call('agents.status', {'job_id':build_job})
    if build_state.get('job_id') != build_job or build_state.get('status') != 'completed' or build_state.get('exit_code') != 0:
        raise ValueError('shard build job has not completed')
    lines = build_state.get('stdout_tail', '').strip().splitlines()
    if not lines:
        raise ValueError('shard build receipt missing')
    built = json.loads(lines[-1])
    expected = {'--journal':rec_required['--journal'], '--journal-sha256':plan_args['--journal-sha256'],
                '--plan':plan_args['--output'], '--plan-sha256':plan['plan_sha256'],
                '--stage':rec_required['--stage'], '--root':BASE.rstrip('/'), '--batch':str(batch)}
    command = build_state.get('command')
    if isinstance(command, list) and len(command) >= 2 and command[1] == BASE + BATCH_BUILDER:
        args = options(command, BATCH_BUILDER)
        run_expected = {k:v for k,v in expected.items() if k != '--batch'}
        run_expected.update({'--receipts':BASE+'recovered-batch66-receipts-v1', '--first':'66001', '--last':'66021', '--seconds':'1800'})
        if (args != run_expected or not 66001 <= batch <= 66021 or built.get('status') != 'completed' or
                built.get('first') != 66001 or built.get('last') != 66021 or built.get('shards') != 21 or
                built.get('coverage') != COVERAGE or not HEX.fullmatch(built.get('summary_sha256', ''))):
            raise ValueError('recovered batch run was not verified')
        summary_hash = built['summary_sha256']
        receipt_ps = f"""$ErrorActionPreference='Stop';$ProgressPreference='SilentlyContinue';$p='{WINDOWS}';$c='{CHECKER}';$r=Join-Path $p 'recovered-batch66-receipts-v1';$s=Join-Path $r 'summary.json';$f=Join-Path $r '{batch}.json';$b=Join-Path $p '{BATCH_BUILDER}';if((Get-FileHash $c -Algorithm SHA256).Hash.ToLower() -ne '{CHECKER_HASH}' -or (Get-FileHash $b -Algorithm SHA256).Hash.ToLower() -ne '{BATCH_BUILDER_HASH}' -or (Get-FileHash $s -Algorithm SHA256).Hash.ToLower() -ne '{summary_hash}'){{throw 'run pin'}};if(-not ((& $c -Path $r -Recurse|ConvertFrom-Json).private_allowlist_pass)){{throw 'run ACL'}};$v=Get-Content -Raw $s|ConvertFrom-Json;if($v.format -ne 'orion-recovered-shard-run-result-v1' -or $v.journal_sha256 -ne '{plan_args['--journal-sha256']}' -or $v.plan_sha256 -ne '{plan['plan_sha256']}' -or $v.first -ne 66001 -or $v.last -ne 66021 -or $v.coverage -ne '{COVERAGE}' -or @($v.receipts).Count -ne 21){{throw 'run identity'}};$match=@($v.receipts|Where-Object {{$_.batch -eq {batch}}});if($match.Count -ne 1 -or (Get-FileHash $f -Algorithm SHA256).Hash.ToLower() -ne $match[0].sha256){{throw 'receipt pin'}};$item=Get-Content -Raw $f|ConvertFrom-Json;if($item.note_count -ne $match[0].files){{throw 'receipt count'}};$item|ConvertTo-Json -Compress"""
        built = powershell(receipt_ps)
        args = expected
    else:
        args = options(command, BUILDER)
    if (args != expected or built.get('batch') != batch or built.get('coverage') != COVERAGE or
            built.get('journal_sha256') != plan_args['--journal-sha256'] or built.get('plan_sha256') != plan['plan_sha256'] or
            not HEX.fullmatch(built.get('index_sha256', '')) or not HEX.fullmatch(built.get('manifest_sha256', '')) or
            type(built.get('note_count')) is not int or not 1 <= built['note_count'] <= 5000 or
            type(built.get('index_bytes')) is not int or not 0 < built['index_bytes'] <= 256*1024*1024):
        raise ValueError('shard build was not verified')
    parent = Path.home()/'Library/Application Support/SecondBrainBridge/orion-snapshots'; private_dir(parent)
    first = parent/'orion-repos-0-remote.json'
    if first.is_symlink() or not first.is_file() or first.stat().st_uid != os.getuid() or first.stat().st_mode & 0o077:
        raise ValueError('unsafe existing registration')
    if json.loads(first.read_text())['source_project_inventory_sha256'] != inventory:
        raise ValueError('project inventory differs from existing registrations')
    existing = [x for x in parent.iterdir() if re.fullmatch(r'orion-(?:repos|recovered)-\d+-remote\.json', x.name)]
    if (parent/f'orion-repos-{batch}-remote.json').exists():
        raise ValueError('batch already registered as a normal snapshot')
    if len(existing) >= 50 and not (parent/f'orion-recovered-{batch}-remote.json').exists():
        raise ValueError('repository query batch limit reached')
    # Only validated integer and fixed SHA-256 values are interpolated here.
    ps = f"""$ErrorActionPreference='Stop';$ProgressPreference='SilentlyContinue';$p='{WINDOWS}';$c='{CHECKER}';$re=Join-Path $p '{RECOVERY_BUNDLE}';$pl=Join-Path $p '{PLANNER}';$b=Join-Path $p '{BUILDER}';$q=Join-Path $p '{QUERY}';$j=Join-Path $p 'recovered-batch66-20261129.sqlite';$plan=Join-Path $p 'recovered-batch66-shard-plan-20261129.json';$d=Join-Path $p 'repository-index-batch{batch}';$m=Join-Path $p 'repository-batch{batch}-recovered';$f=Join-Path $d 'knowledge.sqlite';$mf=Join-Path $m 'manifest.json';if((Get-FileHash $c -Algorithm SHA256).Hash.ToLower() -ne '{CHECKER_HASH}' -or (Get-FileHash $re -Algorithm SHA256).Hash.ToLower() -ne '{RECOVERY_HASH}' -or (Get-FileHash $pl -Algorithm SHA256).Hash.ToLower() -ne '{PLANNER_HASH}' -or (Get-FileHash $b -Algorithm SHA256).Hash.ToLower() -ne '{BUILDER_HASH}' -or (Get-FileHash $q -Algorithm SHA256).Hash.ToLower() -ne '{QUERY_HASH}' -or (Get-FileHash $j -Algorithm SHA256).Hash.ToLower() -ne '{plan_args['--journal-sha256']}' -or (Get-FileHash $plan -Algorithm SHA256).Hash.ToLower() -ne '{plan['plan_sha256']}' -or (Get-FileHash $f -Algorithm SHA256).Hash.ToLower() -ne '{built['index_sha256']}' -or (Get-FileHash $mf -Algorithm SHA256).Hash.ToLower() -ne '{built['manifest_sha256']}'){{throw 'pin mismatch'}};foreach($x in @($q,$j,$plan,$d,$m)){{if(-not ((& $c -Path $x -Recurse|ConvertFrom-Json).private_allowlist_pass)){{throw 'ACL'}}}};$v=Get-Content -Raw $mf|ConvertFrom-Json;if($v.format -ne 'orion-repository-recovered-shard-v1' -or $v.batch -ne {batch} -or $v.source_start_index -ne 66 -or $v.stage_job -ne '{stage_job}' -or $v.plan_sha256 -ne '{plan['plan_sha256']}' -or $v.journal_sha256 -ne '{plan_args['--journal-sha256']}' -or $v.project_inventory_sha256 -ne '{inventory}' -or $v.coverage -ne '{COVERAGE}' -or @($v.files).Count -ne {built['note_count']}){{throw 'manifest identity'}};$sample=[string]$v.files[0].staged_file;if($sample -notmatch '^[a-f0-9]{{64}}\.md$'){{throw 'sample identity'}};[pscustomobject]@{{sample=$sample.Substring(0,64);private=$true}}|ConvertTo-Json -Compress"""
    checked = powershell(ps)
    if checked.get('private') is not True or not HEX.fullmatch(checked.get('sample', '')):
        raise ValueError('remote verification failed')
    request = {'action':'read','batches':[{'batch':batch,'sha256':built['index_sha256'],'note_count':built['note_count']}],
               'id':checked['sample'],'offset':0,'limit':100}
    query_ps = f"$ErrorActionPreference='Stop';$q='{WINDOWS}\\{QUERY}';if((Get-FileHash $q -Algorithm SHA256).Hash.ToLower() -ne '{QUERY_HASH}'){{throw 'query pin'}};$v=[Console]::In.ReadToEnd();$v | & 'C:\\Users\\Isaia\\AppData\\Local\\Programs\\Python\\Python311\\python.exe' $q;exit $LASTEXITCODE"
    read = powershell(query_ps, json.dumps(request))
    if (read.get('source_id') != f'orion-repos-{batch}' or read.get('batch') != batch or
            read.get('note_count') != built['note_count'] or read.get('coverage') != COVERAGE or
            read.get('untrusted_source_text') is not True or not isinstance(read.get('body'), str) or not read['body']):
        raise ValueError('independent recovered-shard read failed')
    record = {'source_id':f'orion-repos-{batch}', 'job_id':build_job, 'stage_job_id':stage_job,
              'recovery_job_id':recovery_job, 'plan_job_id':plan_job, 'sha256':built['index_sha256'],
              'bytes':built['index_bytes'], 'note_count':built['note_count'], 'indexed_at':built['indexed_at'],
              'coverage':COVERAGE, 'source_project_inventory_sha256':inventory,
              'stage_manifest_sha256':built['manifest_sha256'], 'source_start_index':66,
              'plan_sha256':plan['plan_sha256'], 'journal_sha256':plan_args['--journal-sha256']}
    # Older MCP clients scan only orion-repos-*. A separate name keeps them
    # from silently exposing recovered material without its partial label.
    target = parent/f'orion-recovered-{batch}-remote.json'
    fd, tmp = tempfile.mkstemp(prefix='.recovered-registration-', dir=parent)
    try:
        with os.fdopen(fd, 'w') as f:
            json.dump(record, f); f.flush(); os.fsync(f.fileno())
        try:
            os.link(tmp, target); already = False
        except FileExistsError:
            if target.is_symlink() or target.stat().st_uid != os.getuid() or target.stat().st_mode & 0o077 or json.loads(target.read_text()) != record:
                raise ValueError('existing registration differs')
            already = True
    finally:
        Path(tmp).unlink(missing_ok=True)
    return {'registered':True, 'already_present':already, 'batch':batch, 'note_count':built['note_count'], 'coverage':COVERAGE}


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--batch', type=int, required=True); p.add_argument('--build-job', required=True)
    p.add_argument('--plan-job', required=True); p.add_argument('--recovery-job', required=True); p.add_argument('--stage-job', required=True)
    a = p.parse_args()
    print(json.dumps(register(a.batch, a.build_job, a.plan_job, a.recovery_job, a.stage_job), separators=(',', ':')))
