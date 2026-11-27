#!/usr/bin/env python3
"""Install only the local second-brain workbench as a user LaunchAgent."""
from __future__ import annotations

import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys

LABEL = 'com.isaiah.second-brain-workbench'


def configuration(node: Path, repo: Path, log_dir: Path) -> dict:
    if not node.is_absolute() or not node.is_file():
        raise ValueError('an existing absolute Node executable is required')
    entry = repo / 'agent' / 'workbench.mjs'
    if not repo.is_absolute() or not entry.is_file():
        raise ValueError('an existing absolute workbench checkout is required')
    return {'Label': LABEL, 'ProgramArguments': [str(node), str(entry)],
            'WorkingDirectory': str(repo), 'RunAtLoad': True,
            'KeepAlive': {'SuccessfulExit': False},
            'StandardOutPath': str(log_dir / 'workbench.stdout.log'),
            'StandardErrorPath': str(log_dir / 'workbench.stderr.log')}


def main() -> None:
    if sys.platform != 'darwin':
        raise RuntimeError('LaunchAgents require macOS')
    node_name = shutil.which('node')
    if not node_name:
        raise RuntimeError('Node is unavailable')
    node = Path(node_name).resolve(strict=True)
    repo = Path(__file__).resolve().parent.parent
    log_dir = Path.home() / 'Library' / 'Application Support' / 'SecondBrainBridge'
    info = log_dir.lstat()
    if not log_dir.is_dir() or log_dir.is_symlink() or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise RuntimeError('workbench log directory must be owner-only and not a symlink')
    plist = Path.home() / 'Library' / 'LaunchAgents' / f'{LABEL}.plist'
    data = plistlib.dumps(configuration(node, repo, log_dir), sort_keys=True)
    try:
        fd = os.open(plist, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        if plist.is_symlink() or plist.read_bytes() != data:
            raise RuntimeError('existing LaunchAgent differs; inspect it rather than replacing it')
    else:
        with os.fdopen(fd, 'wb') as file:
            file.write(data)
    target = f'gui/{os.getuid()}/{LABEL}'
    existing = subprocess.run(['launchctl', 'print', target], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if existing.returncode:
        subprocess.run(['launchctl', 'bootstrap', f'gui/{os.getuid()}', str(plist)], check=True)
    print(f'Installed {LABEL}; local URL http://127.0.0.1:8842')


if __name__ == '__main__':
    main()
