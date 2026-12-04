#!/usr/bin/env python3
"""Prepare a separate Orion release with repository staging; never switch it.

All paths are supplied by the operator and must already be real paths, except
the new release and registry. The registry is private and points at the copied
release's ACL checker. Existing files are never overwritten.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys

KIND = 'knowledge.repository_stage'
FILES = {'orion_workers.py': 'workers/orion_workers.py',
         'orion-worker-job.schema.json': 'shared/orion-worker-job.schema.json',
         'repository_stage_worker.py': 'workers/repository_stage_worker.py'}


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def real(path: Path, directory: bool = False) -> Path:
    if not path.is_absolute() or path.resolve(strict=True) != path:
        raise ValueError('input must be an absolute real path')
    if directory and not path.is_dir():
        raise ValueError('input directory required')
    if not directory and not path.is_file():
        raise ValueError('input file required')
    return path


def no_reparse_points(root: Path) -> None:
    # Reject symlinks and Windows junctions rather than copying pointers to an
    # external tree into a supposedly retained release.
    for parent, dirs, files in os.walk(root, followlinks=False):
        for name in dirs + files:
            path = Path(parent) / name
            info = path.lstat()
            if path.is_symlink() or getattr(info, 'st_file_attributes', 0) & 0x400:
                raise ValueError('retained runtime contains a reparse point')


def prepare(old: Path, extension: Path, launcher: Path, launcher_sha: str,
            output: Path, registry: Path, source: Path, bundle: Path,
            bundle_sha: str, checker_sha: str, manifest_sha: str) -> dict:
    for p in (old, extension, source, output.parent, registry.parent):
        real(p, directory=True)
    for p in (launcher, bundle):
        real(p)
    if output.exists() or registry.exists() or not output.is_absolute() or not registry.is_absolute():
        raise ValueError('release and registry must be new absolute paths')
    if old in output.parents or output in old.parents or source in output.parents or output in source.parents or source in registry.parents:
        raise ValueError('output and registry must be outside the input trees')
    if old not in launcher.parents or extension in output.parents or output in extension.parents:
        raise ValueError('launcher or release location is invalid')
    if "'" in str(registry) or '\n' in str(registry) or '\r' in str(registry):
        raise ValueError('unsupported registry path')
    if sha(extension / 'manifest.json') != manifest_sha:
        raise ValueError('extension manifest hash mismatch')
    manifest = json.loads((extension / 'manifest.json').read_text(encoding='utf8'))
    if manifest.get('deployed') is not False or manifest.get('job_type') != KIND or set(manifest.get('files', {})) != set(FILES):
        raise ValueError('unexpected prepared extension')
    if any(sha(extension / name) != expected for name, expected in manifest['files'].items()):
        raise ValueError('extension file hash mismatch')
    if sha(old / FILES['orion_workers.py']) != manifest['input_worker_sha256'] or sha(old / FILES['orion-worker-job.schema.json']) != manifest['input_schema_sha256']:
        raise ValueError('retained runtime changed')
    if sha(launcher) != launcher_sha or sha(bundle) != bundle_sha:
        raise ValueError('launcher or staging bundle hash mismatch')
    checker = old / 'workers/check_private_acl.ps1'
    if sha(checker) != checker_sha:
        raise ValueError('ACL checker hash mismatch')
    original = launcher.read_text(encoding='utf-8-sig')
    anchor = '$ErrorActionPreference = "Stop"'
    if original.count(anchor) != 1 or 'ORION_REPOSITORY_STAGE_REGISTRY' in original:
        raise ValueError('launcher cannot be safely extended')
    if original.count('ORION_KNOWLEDGE_INDEX_REGISTRY') != 1 or original.count(checker_sha) != 1:
        raise ValueError('launcher does not retain the expected knowledge configuration')
    ast.parse((extension / 'orion_workers.py').read_text(encoding='utf8'))
    ast.parse((extension / 'repository_stage_worker.py').read_text(encoding='utf8'))
    before = json.loads((old / FILES['orion-worker-job.schema.json']).read_text(encoding='utf8'))['properties']['job_type']['enum']
    after = json.loads((extension / 'orion-worker-job.schema.json').read_text(encoding='utf8'))['properties']['job_type']['enum']
    if KIND in before or len(before) != len(set(before)) or after != before + [KIND] or 'knowledge.vault_index' not in before:
        raise ValueError('schema is not an additive repository-stage extension')
    no_reparse_points(old)
    shutil.copytree(old, output, symlinks=False)
    for original_path in old.rglob('*'):
        copied = output / original_path.relative_to(old)
        if original_path.is_file() and (not copied.is_file() or sha(original_path) != sha(copied)):
            raise RuntimeError('retained runtime copy differs from its source')
    for name, target in FILES.items():
        dest = output / target
        shutil.copyfile(extension / name, dest)
        if sha(dest) != manifest['files'][name]:
            raise RuntimeError('extension copy changed')
    new_checker = output / 'workers/check_private_acl.ps1'
    if sha(new_checker) != checker_sha:
        raise RuntimeError('copied ACL checker changed')
    new_launcher = output / 'repository-stage-launcher.ps1'
    if new_launcher.exists():
        raise ValueError('launcher output already exists')
    replacement = anchor + "\n$env:ORION_REPOSITORY_STAGE_REGISTRY = '" + str(registry) + "'"
    with new_launcher.open('x', encoding='utf8', newline='') as f:
        f.write(original.replace(anchor, replacement, 1))
    entry = {'source_root': str(source), 'bundle_path': str(bundle), 'bundle_sha256': bundle_sha,
             'handler_sha256': manifest['files']['repository_stage_worker.py'],
             'acl_checker_path': str(new_checker), 'acl_checker_sha256': checker_sha}
    data = {'schema_version': '1.0', 'repository_sets': {'coding': entry}}
    # Registry ACL is inherited from its already private parent and must be
    # independently verified on Orion before this release is activated.
    with registry.open('x', encoding='utf8') as f:
        json.dump(data, f, indent=2)
        f.write('\n')
    result = {'old_runtime': str(old), 'new_runtime': str(output), 'old_launcher': str(launcher),
              'new_launcher': str(new_launcher), 'launcher_sha256': sha(new_launcher),
              'registry': str(registry), 'registry_sha256': sha(registry),
              'bundle_sha256': bundle_sha, 'extension_files': manifest['files'],
              'checker_sha256': checker_sha, 'extension_manifest_sha256': manifest_sha, 'deployed': False}
    with (output / 'REPOSITORY-STAGE-PREPARED.json').open('x', encoding='utf8') as f:
        json.dump(result, f, indent=2)
        f.write('\n')
    return result


if __name__ == '__main__':
    if sys.platform != 'win32':
        raise RuntimeError('run the preparation command on Orion Windows')
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('old', 'extension', 'launcher', 'output', 'registry', 'source', 'bundle'):
        p.add_argument('--' + name, required=True, type=Path)
    for name in ('launcher-sha', 'bundle-sha', 'checker-sha', 'manifest-sha'):
        p.add_argument('--' + name, required=True)
    a = p.parse_args()
    print(json.dumps(prepare(a.old, a.extension, a.launcher, a.launcher_sha, a.output,
                             a.registry, a.source, a.bundle, a.bundle_sha, a.checker_sha, a.manifest_sha)))
