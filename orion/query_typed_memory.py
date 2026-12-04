#!/usr/bin/env python3
"""Read one typed Orion memory-refresh result; caller must enforce private ACLs.

The production entry point fixes the private job root. It accepts a job ID,
never an index path. Integrity and bounded read checks are shared with the
existing memory query implementation.
"""
import json
from pathlib import Path
import re
import stat
import sys

from query_live_memory import query

ROOT = Path('C:/Users/Isaia/AppData/Local/SecondBrainOrion/private/jobs')
JOB = re.compile(r'wrk_[a-f0-9]{32}\Z')


def real_directory(path: Path) -> Path:
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode)
            or getattr(info, 'st_file_attributes', 0) & 0x400
            or path.resolve(strict=True) != path):
        raise ValueError('unsafe job directory')
    return path


def query_job(root: Path, request: dict) -> dict:
    if not isinstance(request, dict) or not JOB.fullmatch(request.get('job_id', '')):
        raise ValueError('invalid job id')
    job_id = request['job_id']
    real_directory(root)
    job = real_directory(root / job_id)
    out = real_directory(job / 'out')
    result = query(out / 'knowledge.sqlite', {k: v for k, v in request.items() if k != 'job_id'})
    return {**result, 'job_id': job_id}


if __name__ == '__main__':
    try:
        raw = sys.stdin.buffer.read(16385)
        if len(raw) > 16384:
            raise ValueError('request too large')
        print(json.dumps(query_job(ROOT, json.loads(raw)), ensure_ascii=True, separators=(',', ':')))
    except Exception as error:
        print(json.dumps({'error': type(error).__name__}), file=sys.stderr)
        sys.exit(1)
