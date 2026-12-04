#!/usr/bin/env python3
"""Package a hash-bound typed Orion memory graph builder."""
import argparse
import hashlib
import json
from pathlib import Path
import re
from zipfile import ZIP_STORED,ZipFile,ZipInfo


def prepare(output,pins):
    if not output.is_absolute() or output.exists() or not output.parent.is_dir() or output.parent.is_symlink():raise ValueError('new output required')
    if set(pins)!={'base','memory'} or any(not isinstance(x,str) or not re.fullmatch(r'[a-f0-9]{64}',x) for x in pins.values()):raise ValueError('invalid input pins')
    root=Path(__file__).resolve().parent
    names=('memory_graph_job_entry.py','refresh_memory_projection.py','query_live_memory.py','enrich_obsidian_repositories.py','enrich_obsidian_conversations.py','extract_vault_stage.py','build_index.py')
    modules={name:(root/name).read_bytes() for name in names}
    modules['__main__.py']=b"import runpy\nrunpy.run_module('memory_graph_job_entry',run_name='__main__')\n"
    modules['graph-pins.json']=json.dumps(pins,sort_keys=True,separators=(',',':')).encode()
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
    return {'sha256':hashlib.sha256(output.read_bytes()).hexdigest(),'pins':pins}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);p.add_argument('--base-sha256',required=True);p.add_argument('--memory-sha256',required=True)
    a=p.parse_args();print(json.dumps(prepare(a.output,{'base':a.base_sha256,'memory':a.memory_sha256})))
