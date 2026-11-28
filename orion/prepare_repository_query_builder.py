#!/usr/bin/env python3
"""Build a deterministic zipapp for bounded repository-shard queries."""
import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile, ZipInfo


def prepare(output:Path):
    if not output.is_absolute() or output.exists() or not output.parent.is_dir():raise ValueError('output must be a new absolute file')
    root=Path(__file__).parent
    files={'__main__.py':(root/'query_repository_batches.py').read_bytes(),
           'query_repository_snapshot.py':(root/'query_repository_snapshot.py').read_bytes()}
    try:
        with output.open('xb') as f:
            with ZipFile(f,'w',compression=ZIP_STORED) as z:
                for name,data in sorted(files.items()):
                    entry=ZipInfo(name,(2020,1,1,0,0,0));entry.external_attr=0o600<<16;z.writestr(entry,data)
    except BaseException:output.unlink(missing_ok=True);raise
    return {'sha256':hashlib.sha256(output.read_bytes()).hexdigest(),'modules':{k:hashlib.sha256(v).hexdigest() for k,v in files.items()}}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True)
    print(json.dumps(prepare(p.parse_args().output)))
