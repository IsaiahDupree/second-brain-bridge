#!/usr/bin/env python3
"""Launch a pinned PDF extractor using Orion's native Windows Python."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

PYTHON = '/mnt/c/Users/Isaia/AppData/Local/Programs/Python/Python311/python.exe'
HEX = re.compile(r'[a-f0-9]{64}\Z')


def win(path: Path) -> str:
    value = str(path)
    if not value.startswith('/mnt/c/') or any(c in value for c in ('\x00', '\n', '\r', '\\')):
        raise ValueError('expected a safe absolute C-drive path')
    return 'C:\\' + value[len('/mnt/c/'):].replace('/', '\\')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--extractor', type=Path, required=True)
    p.add_argument('--extractor-sha256', required=True)
    p.add_argument('--manifest', type=Path, required=True)
    p.add_argument('--manifest-sha256', required=True)
    p.add_argument('--source', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    for path, expected in ((a.extractor, a.extractor_sha256), (a.manifest, a.manifest_sha256)):
        if not HEX.fullmatch(expected) or not path.is_file() or path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError('input pin mismatch')
    for path in (a.extractor, a.manifest, a.source, a.output):
        win(path)
    if a.output.exists() or not a.output.parent.is_dir():
        raise ValueError('output must be new')
    command = [PYTHON, win(a.extractor), '--manifest', win(a.manifest), '--source', win(a.source), '--output', win(a.output)]
    result = subprocess.run(command, capture_output=True, text=True, timeout=900)
    if result.returncode:
        raise RuntimeError('native PDF extractor failed: ' + result.stderr[-2000:])
    summary = json.loads(result.stdout)
    if summary.get('manifest_sha256') != a.manifest_sha256 or summary.get('format') != 'engineering-pdf-extraction-v1':
        raise ValueError('extractor receipt mismatch')
    print(json.dumps(summary, sort_keys=True))


if __name__ == '__main__':
    main()
