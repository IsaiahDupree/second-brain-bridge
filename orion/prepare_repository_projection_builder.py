#!/usr/bin/env python3
"""Package the current source-checked repository projection builder for Orion."""
import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile, ZipInfo


def prepare(output: Path) -> dict:
    if not output.is_absolute() or output.exists() or not output.parent.is_dir() or output.parent.is_symlink():
        raise ValueError('output must be a new absolute file in a real directory')
    root = Path(__file__).resolve().parent
    files = {
        '__main__.py': b"import runpy\nrunpy.run_module('enrich_obsidian_repositories',run_name='__main__')\n",
        'enrich_obsidian_conversations.py': (root / 'enrich_obsidian_conversations.py').read_bytes(),
        'enrich_obsidian_repositories.py': (root / 'enrich_obsidian_repositories.py').read_bytes(),
    }
    try:
        with output.open('xb') as stream:
            with ZipFile(stream, 'w', compression=ZIP_STORED) as archive:
                for name, data in sorted(files.items()):
                    entry = ZipInfo(name, (2020, 1, 1, 0, 0, 0))
                    entry.external_attr = 0o600 << 16
                    archive.writestr(entry, data)
    except BaseException:
        output.unlink(missing_ok=True)
        raise
    return {'sha256': hashlib.sha256(output.read_bytes()).hexdigest(),
            'modules': {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    print(json.dumps(prepare(parser.parse_args().output)))
