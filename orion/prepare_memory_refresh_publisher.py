#!/usr/bin/env python3
"""Build a reproducible Orion memory-publication helper without deploying it."""
import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZIP_STORED,ZipFile,ZipInfo


def prepare(output):
    if not output.is_absolute() or output.exists() or not output.parent.is_dir() or output.parent.is_symlink():raise ValueError('new output file required')
    root=Path(__file__).resolve().parent
    modules={'__main__.py':b"import runpy\nrunpy.run_module('publish_memory_refresh',run_name='__main__')\n",
             **{name:(root/name).read_bytes() for name in ('publish_memory_refresh.py','verify_live_memory_index.py','query_live_memory.py')}}
    created=False
    try:
        with output.open('xb') as stream:
            created=True
            with ZipFile(stream,'w',compression=ZIP_STORED) as archive:
                for name,data in sorted(modules.items()):
                    info=ZipInfo(name,(2020,1,1,0,0,0));info.external_attr=0o600<<16;archive.writestr(info,data)
    except BaseException:
        if created:output.unlink(missing_ok=True)
        raise
    return {'sha256':hashlib.sha256(output.read_bytes()).hexdigest(),'modules':{k:hashlib.sha256(v).hexdigest() for k,v in modules.items()}}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True)
    print(json.dumps(prepare(p.parse_args().output)))
