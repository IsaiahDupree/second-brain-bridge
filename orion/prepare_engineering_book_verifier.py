#!/usr/bin/env python3
"""Package the independent engineering-book index verifier."""
import argparse,hashlib,json
from pathlib import Path
from zipfile import ZIP_STORED,ZipFile,ZipInfo


def prepare(output):
    if not output.is_absolute() or output.exists() or not output.parent.is_dir():raise ValueError('new output required')
    root=Path(__file__).resolve().parent
    modules={'__main__.py':b"import runpy\nrunpy.run_module('verify_engineering_books',run_name='__main__')\n",
             **{n:(root/n).read_bytes() for n in ('verify_engineering_books.py','query_engineering_books.py')}}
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
    return {'sha256':hashlib.sha256(output.read_bytes()).hexdigest(),'modules':{n:hashlib.sha256(data).hexdigest() for n,data in modules.items()}}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);print(json.dumps(prepare(p.parse_args().output)))
