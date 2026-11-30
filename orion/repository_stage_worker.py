"""Registry-pinned private repository staging for Orion's typed worker queue.

This handler only stages a selected bounded set; indexing and independent
verification are separate jobs. The registered sources are untrusted and the
stager's secret filters are heuristic, not a guarantee.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import platform
import re

from workers import knowledge_worker as common

KIND = 'knowledge.repository_stage'
PARAMETERS = ['repository_set_id', 'registry_sha256', 'bundle_sha256', 'start', 'max_projects', 'timeout_sec']
ID = re.compile(r'[a-z0-9][a-z0-9-]{0,63}\Z')
HEX = re.compile(r'[a-f0-9]{64}\Z')
FIELDS = {'source_root', 'bundle_path', 'bundle_sha256', 'handler_sha256', 'acl_checker_path', 'acl_checker_sha256'}


def registry_path() -> Path:
    value = os.environ.get('ORION_REPOSITORY_STAGE_REGISTRY')
    if not value:
        raise ValueError('repository staging registry is not configured')
    return common.safe_path(value)


def registered(set_id: str, registry_sha: str, bundle_sha: str) -> dict:
    if not isinstance(set_id, str) or not ID.fullmatch(set_id) or not HEX.fullmatch(registry_sha or '') or not HEX.fullmatch(bundle_sha or ''):
        raise ValueError('repository identity and SHA-256 pins are required')
    registry = registry_path()
    if registry.stat().st_size > 1024 * 1024:
        raise ValueError('registry exceeds size limit')
    raw = registry.read_bytes()
    if hashlib.sha256(raw).hexdigest() != registry_sha:
        raise ValueError('registry hash mismatch')
    document = json.loads(raw)
    entry = document.get('repository_sets', {}).get(set_id) if document.get('schema_version') == '1.0' else None
    if not isinstance(entry, dict) or set(entry) != FIELDS:
        raise ValueError('repository set is not registered with complete pins')
    source = common.safe_path(entry['source_root'], directory=True)
    bundle = common.safe_path(entry['bundle_path'])
    checker = common.safe_path(entry['acl_checker_path'])
    if source == bundle.parent or source in bundle.parents or source == registry.parent or source in registry.parents:
        raise ValueError('registry and bundle must be outside the source tree')
    if entry['bundle_sha256'] != bundle_sha or common.sha(bundle) != bundle_sha:
        raise ValueError('bundle hash mismatch')
    if not HEX.fullmatch(entry.get('handler_sha256') or '') or common.sha(Path(__file__).resolve()) != entry['handler_sha256']:
        raise ValueError('handler hash mismatch')
    if not HEX.fullmatch(entry.get('acl_checker_sha256') or '') or common.sha(checker) != entry['acl_checker_sha256']:
        raise ValueError('ACL checker hash mismatch')
    if checker != Path(common.__file__).with_name('check_private_acl.ps1').resolve() or entry['acl_checker_sha256'] != os.environ.get('ORION_KNOWLEDGE_ACL_CHECKER_SHA256'):
        raise ValueError('private-root ACL checker pin mismatch')
    return entry


def validate(params: dict, input_root: Path) -> tuple[dict, str, int]:
    if not isinstance(params, dict) or set(params) - set(PARAMETERS):
        raise ValueError('only registered set, pins and bounded batch parameters are accepted')
    start, count, timeout = params.get('start'), params.get('max_projects'), params.get('timeout_sec', 1800)
    if type(start) is not int or not 0 <= start <= 100000 or type(count) is not int or not 1 <= count <= 10 or type(timeout) is not int or not 30 <= timeout <= 3600:
        raise ValueError('invalid batch or deadline')
    registered(params.get('repository_set_id'), params.get('registry_sha256'), params.get('bundle_sha256'))
    return {key: params[key] for key in PARAMETERS if key != 'timeout_sec'} | {'timeout_sec': timeout}, 'cpu-heavy', 0


def wsl_path(path: str) -> str:
    p = PureWindowsPath(path)
    if not p.is_absolute() or not re.fullmatch(r'[A-Za-z]:', p.drive) or any(part in ('.', '..') for part in p.parts[1:]):
        raise ValueError('only absolute local-drive paths are supported')
    return '/mnt/' + p.drive[0].lower() + '/' + '/'.join(p.parts[1:])


def command(job: dict, job_dir: Path, input_root: Path, environment: dict) -> tuple[list[str], Path, dict[str, str]]:
    params = job['params']
    actual, _, _ = validate(params, input_root)
    if actual != params or platform.system() != 'Windows':
        raise ValueError('job parameters changed or host is not Orion Windows')
    entry = registered(params['repository_set_id'], params['registry_sha256'], params['bundle_sha256'])
    output = common.safe_path(str(job_dir / 'out'), directory=True)
    if any(output.iterdir()):
        raise ValueError('job output must be empty')
    checker = Path(entry['acl_checker_path'])
    for path, harden in [(registry_path(), False), (Path(entry['bundle_path']), False),
                         (common.safe_path(str(job_dir.parent), directory=True), False),
                         (common.safe_path(str(job_dir), directory=True), False), (output, True)]:
        common.inspect_acl(checker, path, harden_empty=harden)
    if any(output.iterdir()):
        raise ValueError('job output changed during ACL verification')
    executable = Path(os.environ['SystemRoot']) / 'System32' / 'wsl.exe'
    executable = common.safe_path(str(executable))
    job['runtime'] = {'repository_set_id': params['repository_set_id'], 'registry_sha256': params['registry_sha256'],
                      'bundle_sha256': params['bundle_sha256'], 'coverage': 'selected_text_and_code_only_not_all_files'}
    args = [str(executable), '-d', 'Ubuntu', '-u', 'root', '--', 'python3', wsl_path(entry['bundle_path']),
            '--source', wsl_path(entry['source_root']), '--destination', wsl_path(str(output / 'repository-stage')),
            '--start', str(params['start']), '--max-projects', str(params['max_projects'])]
    return args, job_dir, environment
