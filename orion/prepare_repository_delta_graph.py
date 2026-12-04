#!/usr/bin/env python3
"""Package a pinned compact repository graph builder for Orion."""
import argparse,hashlib,json,re
from pathlib import Path
from zipfile import ZIP_STORED,ZipFile,ZipInfo

def prepare(output,pin):
    if not output.is_absolute() or output.exists() or not output.parent.is_dir() or output.parent.is_symlink() or not re.fullmatch(r'[a-f0-9]{64}',pin):raise ValueError('new output and registration hash required')
    root=Path(__file__).resolve().parent;names=('repository_delta_graph_job.py','enrich_obsidian_repositories.py','enrich_obsidian_conversations.py','build_index.py','extract_vault_stage.py')
    modules={n:(root/n).read_bytes() for n in names};modules['__main__.py']=b"import runpy\nrunpy.run_module('repository_delta_graph_job',run_name='__main__')\n";modules['pins.json']=json.dumps({'registrations':pin},sort_keys=True).encode()
    created=False
    try:
        with output.open('xb') as f:
            created=True
            with ZipFile(f,'w',compression=ZIP_STORED) as z:
                for n,data in sorted(modules.items()):
                    info=ZipInfo(n,(2020,1,1,0,0,0));info.external_attr=0o600<<16;z.writestr(info,data)
    except BaseException:
        if created:output.unlink(missing_ok=True)
        raise
    return {'sha256':hashlib.sha256(output.read_bytes()).hexdigest()}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);p.add_argument('--registrations-sha256',required=True);a=p.parse_args();print(json.dumps(prepare(a.output,a.registrations_sha256)))
