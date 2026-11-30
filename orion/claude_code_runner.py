#!/usr/bin/env python3
"""Run one included-subscription Claude Code task on Orion from a private prompt.

The operator must verify the matching account's use-after-limit controls before
invoking this helper. Authentication status alone cannot verify spending. Input
is passed to the native executable over stdin: Windows PowerShell's legacy
native argument handling splits multi-line prompts. The caller must provision
and verify the Windows ACL on the prompt/result directory before use.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import stat
import subprocess
import time

CLAUDE = '/mnt/c/Users/Isaia/.local/bin/claude.exe'
PRIVATE_ROOT = Path('/mnt/c/Users/Isaia/AppData/Local/SecondBrainOrion/private/claude-indexing-20261127')
MAX_PROMPT = 256 * 1024
MAX_OUTPUT = 4 * 1024 * 1024


def private_child(root: Path, name: str) -> Path:
    if not name or name in ('.', '..') or Path(name).name != name or '/' in name or '\\' in name:
        raise ValueError('Use a single private file name')
    if root.is_symlink() or root.resolve(strict=True) != root or not root.is_dir():
        raise ValueError('Private directory must be an existing real directory')
    return root / name


def read_prompt(path: Path) -> bytes:
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_PROMPT:
        raise ValueError('Prompt must be a bounded regular file')
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0)
    fd = os.open(path, flags)
    with os.fdopen(fd, 'rb') as stream:
        opened = os.fstat(stream.fileno())
        if (info.st_dev, info.st_ino, info.st_size) != (opened.st_dev, opened.st_ino, opened.st_size):
            raise ValueError('Prompt changed before reading')
        data = stream.read(MAX_PROMPT + 1)
    if not data or len(data) != info.st_size:
        raise ValueError('Prompt is empty, changed, or exceeds the limit')
    data.decode('utf-8', 'strict')
    return data


def run(prompt_name: str, result_name: str, expected_org: str, timeout: int, root: Path = PRIVATE_ROOT) -> dict:
    if not expected_org or len(expected_org) > 100 or not 1 <= timeout <= 360:
        raise ValueError('Expected organization and a timeout of 1–360 seconds are required')
    prompt_path = private_child(root, prompt_name)
    result_path = private_child(root, result_name)
    if prompt_path == result_path:
        raise ValueError('Prompt and result must be different files')
    prompt = read_prompt(prompt_path)
    env = os.environ.copy()
    for key in ('ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN', 'ANTHROPIC_BASE_URL'):
        env.pop(key, None)
    auth = subprocess.run([CLAUDE, 'auth', 'status', '--json'], capture_output=True, timeout=20, env=env, check=True)
    status = json.loads(auth.stdout)
    if not (status.get('loggedIn') is True and status.get('authMethod') == 'claude.ai'
            and status.get('subscriptionType') == 'pro' and status.get('orgId') == expected_org):
        raise ValueError('Claude account does not match the verified Pro organization')
    # Reserve the name before making a hosted call, and never replace an old result.
    fd = os.open(result_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    started = time.monotonic()
    with os.fdopen(fd, 'w', encoding='utf-8') as out:
        try:
            proc = subprocess.run([CLAUDE, '--print', '--tools=', '--strict-mcp-config',
                                   '--setting-sources=', '--no-session-persistence', '--output-format', 'json'],
                                  input=prompt, capture_output=True, timeout=timeout, env=env)
            if len(proc.stdout) > MAX_OUTPUT or len(proc.stderr) > MAX_OUTPUT:
                raise ValueError('Claude output exceeded limit')
            stdout = proc.stdout.decode('utf-8', 'replace')
            try:
                response = json.loads(stdout)
                response_ok = isinstance(response, dict) and response.get('is_error') is False and response.get('subtype') == 'success'
            except ValueError:
                response_ok = False
            record = {'exit_code': proc.returncode or (0 if response_ok else 1),
                      'elapsed_seconds': round(time.monotonic() - started, 1),
                      'stdout': stdout, 'stderr': proc.stderr.decode('utf-8', 'replace')}
        except subprocess.TimeoutExpired:
            record = {'exit_code': 124, 'elapsed_seconds': round(time.monotonic() - started, 1),
                      'stdout': '', 'stderr': 'Claude Code timed out'}
        json.dump(record, out, ensure_ascii=False)
        out.flush()
        os.fsync(out.fileno())
    return {'exit_code': record['exit_code'], 'elapsed_seconds': record['elapsed_seconds'],
            'result_file': result_path.name}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prompt-file', required=True, help='File name inside the verified private directory')
    parser.add_argument('--result-file', required=True, help='New file name inside the verified private directory')
    parser.add_argument('--expected-org', required=True)
    parser.add_argument('--timeout', type=int, default=360)
    args = parser.parse_args()
    result = run(args.prompt_file, args.result_file, args.expected_org, args.timeout)
    print(json.dumps(result, separators=(',', ':')), flush=True)
    if result['exit_code']:
        raise SystemExit(result['exit_code'])


if __name__ == '__main__':
    main()
