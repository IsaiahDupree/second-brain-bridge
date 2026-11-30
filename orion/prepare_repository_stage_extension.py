#!/usr/bin/env python3
"""Prepare, but do not deploy, a pinned additive repository-stage worker."""
import argparse
import ast
import hashlib
import json
from pathlib import Path

KIND = 'knowledge.repository_stage'


def prepare(worker: Path, schema: Path, worker_sha256: str, schema_sha256: str, output: Path) -> dict:
    original, schema_raw = worker.read_bytes(), schema.read_bytes()
    if hashlib.sha256(original).hexdigest() != worker_sha256 or hashlib.sha256(schema_raw).hexdigest() != schema_sha256:
        raise ValueError('runtime input hash mismatch')
    text = original.decode('utf8')
    if KIND in text:
        raise ValueError('repository-stage job already present')
    replacements = [
        ('from workers import knowledge_worker, private_job_routing\n',
         'from workers import knowledge_worker, private_job_routing, repository_stage_worker\n'),
        ('JOB_TYPES: dict[str, dict[str, Any]] = {\n',
         'JOB_TYPES: dict[str, dict[str, Any]] = {\n    "knowledge.repository_stage": {"runtime": "pinned-private-repository-stage", "description": "Stage a registered filtered repository batch on Orion.", "parameters": repository_stage_worker.PARAMETERS},\n'),
        ('    if job_type == "knowledge.vault_index":\n        return knowledge_worker.validate(params, input_root)\n',
         '    if job_type == "knowledge.repository_stage":\n        return repository_stage_worker.validate(params, input_root)\n    if job_type == "knowledge.vault_index":\n        return knowledge_worker.validate(params, input_root)\n'),
        ('        if job["job_type"] == "knowledge.vault_index":\n            return knowledge_worker.command(job, job_dir, self.config.input_root, environment)\n',
         '        if job["job_type"] == "knowledge.repository_stage":\n            return repository_stage_worker.command(job, job_dir, self.config.input_root, environment)\n        if job["job_type"] == "knowledge.vault_index":\n            return knowledge_worker.command(job, job_dir, self.config.input_root, environment)\n'),
    ]
    for old, new in replacements:
        if text.count(old) != 1:
            raise ValueError('runtime integration anchor missing or ambiguous')
        text = text.replace(old, new, 1)
    old = '        if job_type == "knowledge.vault_index":\n'
    if text.count(old) != 3:
        raise ValueError('private job routing anchors missing or ambiguous')
    text = text.replace(old, '        if job_type in {"knowledge.vault_index", "knowledge.repository_stage"}:\n')
    ast.parse(text)
    data = json.loads(schema_raw); kinds = data['properties']['job_type']['enum']
    if KIND in kinds or 'knowledge.vault_index' not in kinds:
        raise ValueError('unexpected worker schema')
    kinds.append(KIND)
    if not output.is_absolute() or output.exists() or not output.parent.is_dir():
        raise ValueError('output must be a new absolute directory')
    output.mkdir(mode=0o700)
    files = {'orion_workers.py':text.encode(),
             'orion-worker-job.schema.json':(json.dumps(data, indent=2, ensure_ascii=False)+'\n').encode(),
             'repository_stage_worker.py':(Path(__file__).parent / 'repository_stage_worker.py').read_bytes()}
    for name, content in files.items():
        path = output / name
        with path.open('xb') as f: f.write(content)
        path.chmod(0o600)
    result = {'input_worker_sha256':worker_sha256,'input_schema_sha256':schema_sha256,'job_type':KIND,
              'files':{name:hashlib.sha256(content).hexdigest() for name,content in files.items()},'deployed':False}
    (output / 'manifest.json').write_text(json.dumps(result, indent=2)+'\n', encoding='utf8')
    return result


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('worker','schema','output'): p.add_argument('--'+name, required=True, type=Path)
    p.add_argument('--worker-sha256', required=True); p.add_argument('--schema-sha256', required=True)
    args = p.parse_args()
    print(json.dumps(prepare(args.worker, args.schema, args.worker_sha256, args.schema_sha256, args.output), indent=2))
