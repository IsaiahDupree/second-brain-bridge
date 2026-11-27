"""Registry-pinned private vault indexing for Orion's typed worker queue.

Callers select a registered vault and hashes, never a path or command. The
operator must stage a stable vault copy and protect the registry and job output
with Windows ACLs before this handler is installed.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import platform
import re
import stat

PARAMETERS = ['vault_id', 'registry_sha256', 'builder_sha256', 'timeout_sec']
ID = re.compile(r'[a-z0-9][a-z0-9-]{0,63}\Z')
HEX = re.compile(r'[a-f0-9]{64}\Z')
FIELDS = {'source_root', 'builder_path', 'builder_sha256', 'python_path', 'python_sha256', 'handler_sha256'}


def sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def safe_path(value: str, *, directory: bool = False) -> Path:
    if not isinstance(value, str):
        raise ValueError('registered path must be a string')
    path = Path(value)
    if not path.is_absolute() or path.resolve(strict=True) != path:
        raise ValueError('registered path must be absolute and cannot traverse links')
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
        raise ValueError('registered path cannot be a link or reparse point')
    if (directory and not stat.S_ISDIR(info.st_mode)) or (not directory and not stat.S_ISREG(info.st_mode)):
        raise ValueError('registered path has the wrong type')
    return path


def registry_path() -> Path:
    if os.environ.get('ORION_KNOWLEDGE_INDEX_REGISTRY'):
        return safe_path(os.environ['ORION_KNOWLEDGE_INDEX_REGISTRY'])
    from shared.receipt import control_home
    return safe_path(str(control_home() / 'knowledge-index-projects.json'))


def registered(vault_id: str, expected_registry: str, expected_builder: str) -> dict:
    if not isinstance(vault_id, str) or not ID.fullmatch(vault_id):
        raise ValueError('invalid vault id')
    if not isinstance(expected_registry, str) or not HEX.fullmatch(expected_registry) or not isinstance(expected_builder, str) or not HEX.fullmatch(expected_builder):
        raise ValueError('registry and builder SHA-256 pins are required')
    registry = registry_path()
    if registry.stat().st_size > 1024 * 1024:
        raise ValueError('registry exceeds size limit')
    raw = registry.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected_registry:
        raise ValueError('registry hash mismatch')
    data = json.loads(raw)
    entry = data.get('vaults', {}).get(vault_id) if data.get('schema_version') == '1.0' else None
    if not isinstance(entry, dict) or set(entry) != FIELDS:
        raise ValueError('vault is not registered with complete pins')
    source = safe_path(entry['source_root'], directory=True)
    builder, python = safe_path(entry['builder_path']), safe_path(entry['python_path'])
    if source in builder.parents or source in python.parents:
        raise ValueError('executable files must be outside the staged vault')
    if entry['builder_sha256'] != expected_builder or sha(builder) != expected_builder:
        raise ValueError('builder hash mismatch')
    if not isinstance(entry['python_sha256'], str) or not HEX.fullmatch(entry['python_sha256']) or sha(python) != entry['python_sha256']:
        raise ValueError('Python runtime hash mismatch')
    if not isinstance(entry['handler_sha256'], str) or not HEX.fullmatch(entry['handler_sha256']) or sha(Path(__file__).resolve()) != entry['handler_sha256']:
        raise ValueError('handler hash mismatch')
    return entry


def validate(params: dict, input_root: Path) -> tuple[dict, str, int]:
    if not isinstance(params, dict) or set(params) - set(PARAMETERS):
        raise ValueError('only registered vault selection, pins and deadline are accepted')
    timeout = params.get('timeout_sec', 900)
    if type(timeout) is not int or not 30 <= timeout <= 3600:
        raise ValueError('timeout must be an integer from 30 to 3600 seconds')
    registered(params.get('vault_id'), params.get('registry_sha256'), params.get('builder_sha256'))
    return {key: params[key] for key in PARAMETERS if key != 'timeout_sec'} | {'timeout_sec': timeout}, 'cpu-heavy', 0


def command(job: dict, job_dir: Path, input_root: Path, environment: dict) -> tuple[list[str], Path, dict[str, str]]:
    params = job['params']
    actual, _, _ = validate({key: params[key] for key in PARAMETERS}, input_root)
    if actual != params:
        raise ValueError('registered context changed after admission')
    if platform.system() != 'Windows':
        raise RuntimeError('knowledge indexing worker requires Orion Windows')
    entry = registered(params['vault_id'], params['registry_sha256'], params['builder_sha256'])
    job['runtime'] = {'vault_id': params['vault_id'], 'builder_sha256': params['builder_sha256'], 'registry_sha256': params['registry_sha256']}
    return [entry['python_path'], entry['builder_path'], '--source', entry['source_root'], '--output', str(job_dir / 'out' / 'knowledge.sqlite'), '--source-id', params['vault_id']], job_dir, environment
