#!/usr/bin/env python3
"""Prepare (never deploy) a hash-bound additive extension of an Orion worker."""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
from pathlib import Path

KIND = 'knowledge.vault_index'


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def prepare(worker: Path, schema: Path, worker_sha: str, schema_sha: str, output: Path) -> dict:
    original, schema_bytes = worker.read_bytes(), schema.read_bytes()
    if digest(original) != worker_sha or digest(schema_bytes) != schema_sha:
        raise ValueError('input source hash mismatch; acquire a fresh runtime snapshot')
    text = original.decode('utf-8')
    if '"' + KIND + '"' in text:
        raise ValueError('extension already present')
    changes = [
        ('JOB_TYPES: dict[str, dict[str, Any]] = {',
         'from workers import knowledge_worker, private_job_routing\n\nJOB_TYPES: dict[str, dict[str, Any]] = {\n'
         '    "knowledge.vault_index": {"runtime": "pinned-private-vault-index", "description": "Index one registered staged private vault on Orion.", "parameters": knowledge_worker.PARAMETERS},'),
        ('    if job_type not in JOB_TYPES:',
         '    if job_type == "knowledge.vault_index":\n        return knowledge_worker.validate(params, input_root)\n    if job_type not in JOB_TYPES:'),
        ('        if job["job_type"] == "simulation.drone_swarm_f1":\n            return drone_swarm_f1.command(job, job_dir, self.config.input_root, environment)',
         '        if job["job_type"] == "knowledge.vault_index":\n            return knowledge_worker.command(job, job_dir, self.config.input_root, environment)\n'
         '        if job["job_type"] == "simulation.drone_swarm_f1":\n            return drone_swarm_f1.command(job, job_dir, self.config.input_root, environment)'),
        ('        input_sha = None\n',
         '        input_sha = None\n        if job_type == "knowledge.vault_index":\n            input_sha = normalized["registry_sha256"]\n'),
        ('        self.jobs_root.mkdir(parents=True, exist_ok=True)\n',
         '        self.jobs_root.mkdir(parents=True, exist_ok=True)\n        self.private_jobs_root = knowledge_worker.configured_private_root()\n        private_job_routing.bind_private_root(self.jobs_root, self.private_jobs_root)\n'),
        ('        return self.jobs_root / job_id\n',
         '        return private_job_routing.job_path(self.jobs_root, self.private_jobs_root, job_id)\n'),
        ('        for path in sorted(self.jobs_root.glob("wrk_*/job.json")):\n            try:\n                job = json.loads(path.read_text(encoding="utf-8"))',
         '        for path, raw in private_job_routing.recovery_contents(self.jobs_root, self.private_jobs_root):\n            try:\n                job = json.loads(raw)'),
        ('        if profile == "gpu-exclusive":\n',
         '        if job_type == "knowledge.vault_index":\n'
         '            if self.private_jobs_root is None:\n'
         '                reasons.append("protected knowledge job root is unavailable")\n'
         '            else:\n'
         '                private_free = shutil.disk_usage(self.private_jobs_root).free / (1024 ** 3)\n'
         '                snapshot["private_output_disk_free_gb"] = round(private_free, 2)\n'
         '                if private_free < minimum_disk:\n'
         '                    reasons.append(f"private output free disk {private_free:.2f} GB is below {minimum_disk:.2f} GB")\n'
         '        if profile == "gpu-exclusive":\n'),
        ('        job_dir = self._job_dir(job_id)\n        (job_dir / "out").mkdir(parents=True)\n',
         '        if job_type == "knowledge.vault_index":\n'
         '            private_root = knowledge_worker.configured_private_root()\n'
         '            if private_root is None or private_root != self.private_jobs_root:\n'
         '                raise RuntimeError("protected knowledge job root is unavailable or changed")\n'
         '            job_dir = private_job_routing.create_private_job(self.jobs_root, private_root, job_id)\n'
         '        else:\n            job_dir = self._job_dir(job_id)\n'
         '        (job_dir / "out").mkdir(parents=True)\n'),
    ]
    for old, new in changes:
        if text.count(old) != 1:
            raise ValueError('worker integration anchor is missing or ambiguous')
        text = text.replace(old, new, 1)
    ast.parse(text)
    data = json.loads(schema_bytes)
    types = data['properties']['job_type']['enum']
    if KIND in types:
        raise ValueError('schema already contains extension')
    types.append(KIND)
    new_schema = (json.dumps(data, indent=2, ensure_ascii=False) + '\n').encode()
    output.mkdir(mode=0o700, parents=False, exist_ok=False)
    files = {'orion_workers.py': text.encode(), 'orion-worker-job.schema.json': new_schema,
             'knowledge_worker.py': (Path(__file__).parent / 'knowledge_worker.py').read_bytes(),
             'private_job_routing.py': (Path(__file__).parent / 'private_job_routing.py').read_bytes(),
             'build_index.py': (Path(__file__).parent / 'build_index.py').read_bytes(),
             'check_private_acl.ps1': (Path(__file__).parent / 'check_private_acl.ps1').read_bytes()}
    for name, content in files.items():
        path = output / name
        with path.open('xb') as file:
            file.write(content)
        path.chmod(0o600)
    manifest = {'input_worker_sha256': worker_sha, 'input_schema_sha256': schema_sha,
                'job_type': KIND, 'files': {name: digest(content) for name, content in files.items()}, 'deployed': False}
    (output / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('worker', 'schema', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--worker-sha256', required=True)
    parser.add_argument('--schema-sha256', required=True)
    args = parser.parse_args()
    print(json.dumps(prepare(args.worker, args.schema, args.worker_sha256, args.schema_sha256, args.output), indent=2))
