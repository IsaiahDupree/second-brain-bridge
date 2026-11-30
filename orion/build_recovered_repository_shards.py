#!/usr/bin/env python3
"""Build recovered repository shards sequentially with resumable receipts.

Caller verifies private ACLs and original job provenance. A shard with output
but no receipt fails closed for manual reconciliation rather than overwriting.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
from pathlib import Path
import stat
import tempfile
import time

from build_recovered_repository_shard import build, pinned
from plan_recovered_repository_shards import HEX, file_sha


def run(journal: Path, journal_sha: str, plan_path: Path, plan_sha: str, stage: Path, root: Path,
        receipts: Path, first: int, last: int, seconds: int = 1800) -> dict:
    pinned(journal, journal_sha, 128 * 1024 * 1024); pinned(plan_path, plan_sha, 1024 * 1024)
    if (type(first) is not int or type(last) is not int or not 0 <= first <= last <= 100000 or
            type(seconds) is not int or not 1 <= seconds <= 3600 or
            not root.is_absolute() or root.is_symlink() or not root.is_dir() or root.resolve(strict=True) != root or
            receipts.parent != root or not receipts.is_absolute() or receipts.is_symlink()):
        raise ValueError('invalid batch run paths or bounds')
    plan = json.loads(plan_path.read_text(encoding='utf-8'))
    if (plan.get('format') != 'orion-repository-recovery-shard-plan-v1' or plan.get('journal_sha256') != journal_sha or
            plan.get('coverage') != 'interrupted_partial_stage_not_complete_project_coverage' or
            not isinstance(plan.get('shards'), list)):
        raise ValueError('invalid shard plan')
    selected = [x for x in plan['shards'] if isinstance(x, dict) and type(x.get('batch')) is int and first <= x['batch'] <= last]
    if len(selected) != last-first+1 or [x['batch'] for x in selected] != list(range(first,last+1)):
        raise ValueError('requested shard range is not contiguous in plan')
    if not receipts.exists():
        receipts.mkdir(mode=0o700)
    info = receipts.lstat()
    if not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode) or receipts.resolve(strict=True) != receipts:
        raise ValueError('unsafe receipt directory')
    lockfd = os.open(receipts/'.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(lockfd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        identity = {'format':'orion-recovered-shard-run-v1','journal_sha256':journal_sha,'plan_sha256':plan_sha,
                    'stage':str(stage),'root':str(root),'first':first,'last':last}
        identity_path = receipts/'run.json'
        if not identity_path.exists():
            with identity_path.open('x',encoding='utf-8') as f:
                json.dump(identity,f,separators=(',',':')); f.flush(); os.fsync(f.fileno())
        elif identity_path.is_symlink() or json.loads(identity_path.read_text()) != identity:
            raise ValueError('existing receipt run identity differs')
        recorded = []; deadline = time.monotonic() + seconds
        for shard in selected:
            if time.monotonic() >= deadline:
                return {'status':'pending','first':first,'last':last,'shards_completed':len(recorded),
                        'files':sum(x['files'] for x in recorded),'coverage':'recovered_partial_interrupted_repository_stage'}
            batch = shard['batch']; receipt = receipts/f'{batch}.json'
            index = root/f'repository-index-batch{batch}'/'knowledge.sqlite'
            manifest = root/f'repository-batch{batch}-recovered'/'manifest.json'
            if receipt.exists():
                if receipt.is_symlink() or not receipt.is_file() or receipt.stat().st_size > 8192:
                    raise ValueError('unsafe shard receipt')
                result = json.loads(receipt.read_text())
                if (result.get('batch') != batch or result.get('plan_sha256') != plan_sha or
                        result.get('journal_sha256') != journal_sha or result.get('note_count') != shard['files'] or
                        result.get('coverage') != 'recovered_partial_interrupted_repository_stage' or
                        not HEX.fullmatch(result.get('index_sha256', '')) or not HEX.fullmatch(result.get('manifest_sha256', ''))):
                    raise ValueError('existing shard receipt differs')
                pinned(index,result['index_sha256'],256*1024*1024); pinned(manifest,result['manifest_sha256'],64*1024*1024)
            else:
                if index.exists() or index.is_symlink() or manifest.exists() or manifest.is_symlink() or index.parent.exists() or manifest.parent.exists():
                    raise ValueError('unreceipted shard output requires reconciliation')
                result = build(journal,journal_sha,plan_path,plan_sha,stage,root,batch)
                fd, tmp_name = tempfile.mkstemp(prefix='.receipt-',dir=receipts)
                try:
                    with os.fdopen(fd,'w',encoding='utf-8') as f:
                        json.dump(result,f,separators=(',',':')); f.flush(); os.fsync(f.fileno())
                    os.link(tmp_name,receipt)
                finally:
                    Path(tmp_name).unlink(missing_ok=True)
            recorded.append({'batch':batch,'sha256':file_sha(receipt),'files':result['note_count']})
            print(json.dumps({'status':'shard_verified','batch':batch,'files':result['note_count']},separators=(',',':')),flush=True)
        summary = {'format':'orion-recovered-shard-run-result-v1','journal_sha256':journal_sha,'plan_sha256':plan_sha,
                   'first':first,'last':last,'coverage':'recovered_partial_interrupted_repository_stage',
                   'files':sum(x['files'] for x in recorded),'receipts':recorded}
        summary_path = receipts/'summary.json'
        if not summary_path.exists():
            with summary_path.open('x',encoding='utf-8') as f:
                json.dump(summary,f,separators=(',',':')); f.flush(); os.fsync(f.fileno())
        elif summary_path.is_symlink() or json.loads(summary_path.read_text()) != summary:
            raise ValueError('existing run summary differs')
        return {'status':'completed','first':first,'last':last,'shards':len(recorded),'files':summary['files'],
                'summary_sha256':file_sha(summary_path),'coverage':summary['coverage']}
    finally:
        os.close(lockfd)


if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--journal',type=Path,required=True);p.add_argument('--journal-sha256',required=True)
    p.add_argument('--plan',type=Path,required=True);p.add_argument('--plan-sha256',required=True)
    p.add_argument('--stage',type=Path,required=True);p.add_argument('--root',type=Path,required=True)
    p.add_argument('--receipts',type=Path,required=True);p.add_argument('--first',type=int,required=True);p.add_argument('--last',type=int,required=True)
    p.add_argument('--seconds',type=int,default=1800)
    a=p.parse_args()
    print(json.dumps(run(a.journal,a.journal_sha256,a.plan,a.plan_sha256,a.stage,a.root,a.receipts,a.first,a.last,a.seconds),separators=(',',':')),flush=True)
