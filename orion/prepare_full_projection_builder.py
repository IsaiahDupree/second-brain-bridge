#!/usr/bin/env python3
"""Prepare a deterministic five-source Orion graph builder."""
import argparse
import hashlib
import json
from pathlib import Path
import re
from zipfile import ZIP_STORED, ZipFile, ZipInfo

FILES = ('build_index.py', 'extract_vault_stage.py', 'enrich_obsidian_conversations.py', 'enrich_obsidian_memory.py')


def prepare(output: Path, pins: dict) -> dict:
    if not output.is_absolute() or output.exists() or not output.parent.is_dir():
        raise ValueError('output must be a new absolute file')
    if set(pins) != {'base', 'chat', 'mac', 'orion', 'memory'} or any(not isinstance(x, str) or not re.fullmatch('[a-f0-9]{64}', x) for x in pins.values()):
        raise ValueError('five SHA-256 source pins required')
    root = Path(__file__).parent
    modules = {name: (root / name).read_bytes() for name in FILES}
    modules['__main__.py'] = (root / 'full_projection_entry.py').read_bytes()
    modules['projection-pins.json'] = json.dumps(pins, sort_keys=True, separators=(',', ':')).encode()
    try:
        with output.open('xb') as f:
            with ZipFile(f, 'w', compression=ZIP_STORED) as archive:
                for name, data in sorted(modules.items()):
                    info = ZipInfo(name, (2020, 1, 1, 0, 0, 0)); info.external_attr = 0o600 << 16
                    archive.writestr(info, data)
    except BaseException:
        output.unlink(missing_ok=True)
        raise
    return {'sha256': hashlib.sha256(output.read_bytes()).hexdigest(), 'pins': pins}


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', type=Path, required=True)
    for key in ('base', 'chat', 'mac', 'orion', 'memory'):
        p.add_argument('--' + key + '-sha256', required=True)
    a = p.parse_args()
    print(json.dumps(prepare(a.output, {k: getattr(a, k + '_sha256') for k in ('base', 'chat', 'mac', 'orion', 'memory')})))
