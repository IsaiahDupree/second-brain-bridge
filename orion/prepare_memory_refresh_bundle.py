#!/usr/bin/env python3
"""Create a reproducible, inspectable local zipapp for Orion memory refresh."""
import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile, ZipInfo


def prepare(output: Path) -> dict:
    if not output.is_absolute() or output.exists() or not output.parent.is_dir():raise ValueError('output must be a new absolute file')
    root=Path(__file__).parent
    names={'__main__.py':'memory_refresh_entry.py','stage_live_vault.py':'stage_live_vault.py',
           'build_index.py':'build_index.py','verify_live_memory_index.py':'verify_live_memory_index.py',
           'query_live_memory.py':'query_live_memory.py'}
    files={target:(root/source).read_bytes() for target,source in names.items()}
    try:
        with output.open('xb') as f:
            with ZipFile(f,'w',compression=ZIP_STORED) as archive:
                for name,body in sorted(files.items()):
                    info=ZipInfo(name,(2020,1,1,0,0,0));info.external_attr=0o600<<16;archive.writestr(info,body)
    except BaseException:
        output.unlink(missing_ok=True);raise
    return {'sha256':hashlib.sha256(output.read_bytes()).hexdigest(),'modules':{name:hashlib.sha256(body).hexdigest() for name,body in files.items()}}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path,required=True)
    print(json.dumps(prepare(parser.parse_args().output)))
