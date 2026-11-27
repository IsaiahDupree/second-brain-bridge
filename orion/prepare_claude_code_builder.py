#!/usr/bin/env python3
"""Build a deterministic self-contained Python zipapp for a pinned Orion job."""
import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile, ZipInfo


FILES = ('build_index.py', 'normalize_claude_code.py', 'normalize_claude_code_parts.py', 'normalize_claude_code_corpus.py')


def prepare(output: Path) -> dict:
    if not output.is_absolute() or output.exists() or not output.parent.is_dir():
        raise ValueError('output must be a new absolute file')
    root = Path(__file__).parent
    modules = {name: (root / name).read_bytes() for name in FILES}
    modules['__main__.py'] = (root / 'claude_code_index_entry.py').read_bytes()
    try:
        with output.open('xb') as target:
            with ZipFile(target, 'w', compression=ZIP_STORED) as archive:
                for name, content in sorted(modules.items()):
                    info = ZipInfo(name, (2020, 1, 1, 0, 0, 0))
                    info.external_attr = 0o600 << 16
                    archive.writestr(info, content)
    except BaseException:
        output.unlink(missing_ok=True)
        raise
    return {'sha256': hashlib.sha256(output.read_bytes()).hexdigest(),
            'modules': {name: hashlib.sha256(data).hexdigest() for name, data in modules.items()}}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    print(json.dumps(prepare(parser.parse_args().output)))
