#!/usr/bin/env python3
"""Prepare the deterministic source-pinned memory projection builder bundle."""
import argparse,hashlib,json,re
from pathlib import Path
from zipfile import ZIP_STORED,ZipFile,ZipInfo

FILES=('build_index.py','extract_vault_stage.py','enrich_obsidian_conversations.py','enrich_obsidian_memory.py')


def prepare(output:Path,pins:dict)->dict:
    if not output.is_absolute() or output.exists() or not output.parent.is_dir():raise ValueError('output must be a new absolute file')
    if set(pins)!={'base','memory'} or any(not isinstance(v,str) or not re.fullmatch('[a-f0-9]{64}',v) for v in pins.values()):raise ValueError('two SHA-256 source pins required')
    root=Path(__file__).parent;modules={name:(root/name).read_bytes() for name in FILES}
    modules['__main__.py']=(root/'memory_projection_entry.py').read_bytes();modules['projection-pins.json']=json.dumps(pins,sort_keys=True,separators=(',',':')).encode()
    try:
        with output.open('xb') as f:
            with ZipFile(f,'w',compression=ZIP_STORED) as archive:
                for name,data in sorted(modules.items()):
                    info=ZipInfo(name,(2020,1,1,0,0,0));info.external_attr=0o600<<16;archive.writestr(info,data)
    except BaseException:
        output.unlink(missing_ok=True);raise
    return {'sha256':hashlib.sha256(output.read_bytes()).hexdigest(),'pins':pins}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);p.add_argument('--base-sha256',required=True);p.add_argument('--memory-sha256',required=True)
    a=p.parse_args();print(json.dumps(prepare(a.output,{'base':a.base_sha256,'memory':a.memory_sha256})))
