#!/usr/bin/env python3
"""Package the typed memory query helper without deploying it."""
import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile, ZipInfo


def prepare(output: Path) -> dict:
    if not output.is_absolute() or output.exists() or not output.parent.is_dir() or output.parent.is_symlink():
        raise ValueError('output must be a new file in a real directory')
    root = Path(__file__).resolve().parent
    modules = {'__main__.py': b"import runpy\nrunpy.run_module('query_typed_memory',run_name='__main__')\n",
               'query_typed_memory.py': (root / 'query_typed_memory.py').read_bytes(),
               'query_live_memory.py': (root / 'query_live_memory.py').read_bytes()}
    created = False
    try:
        with output.open('xb') as stream:
            created = True
            with ZipFile(stream, 'w', compression=ZIP_STORED) as archive:
                for name, data in sorted(modules.items()):
                    info = ZipInfo(name, (2020, 1, 1, 0, 0, 0))
                    info.external_attr = 0o600 << 16
                    archive.writestr(info, data)
    except BaseException:
        if created:
            output.unlink(missing_ok=True)
        raise
    return {'sha256': hashlib.sha256(output.read_bytes()).hexdigest(),
            'modules': {name: hashlib.sha256(data).hexdigest() for name, data in modules.items()}}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    print(json.dumps(prepare(parser.parse_args().output)))
