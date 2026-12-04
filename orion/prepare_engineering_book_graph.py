#!/usr/bin/env python3
"""Package a pinned typed Orion engineering-book graph builder."""
import argparse,hashlib,json,re
from pathlib import Path
from zipfile import ZIP_STORED,ZipFile,ZipInfo


def prepare(output,pins):
    if not output.is_absolute() or output.exists() or not output.parent.is_dir() or output.parent.is_symlink():raise ValueError('new output required')
    if set(pins)!={'index','manifest','coverage','links'} or any(not isinstance(x,str) or not re.fullmatch(r'[a-f0-9]{64}',x) for x in pins.values()):raise ValueError('invalid graph pins')
    root=Path(__file__).resolve().parent
    names=('engineering_book_graph_job.py','verify_engineering_books.py','query_engineering_books.py','build_index.py','extract_vault_stage.py')
    modules={n:(root/n).read_bytes() for n in names};modules['__main__.py']=b"import runpy\nrunpy.run_module('engineering_book_graph_job',run_name='__main__')\n";modules['graph-pins.json']=json.dumps(pins,sort_keys=True,separators=(',',':')).encode()
    created=False
    try:
        with output.open('xb') as f:
            created=True
            with ZipFile(f,'w',compression=ZIP_STORED) as z:
                for name,data in sorted(modules.items()):
                    info=ZipInfo(name,(2020,1,1,0,0,0));info.external_attr=0o600<<16;z.writestr(info,data)
    except BaseException:
        if created:output.unlink(missing_ok=True)
        raise
    return {'sha256':hashlib.sha256(output.read_bytes()).hexdigest(),'pins':pins}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True)
    for name in ('index','manifest','coverage','links'):p.add_argument('--'+name+'-sha256',required=True)
    a=p.parse_args();print(json.dumps(prepare(a.output,{n:getattr(a,n+'_sha256') for n in ('index','manifest','coverage','links')})))
