"""Private job-path routing for an additive Orion worker integration.

The operator must provision and verify a protected private root before use.
This module does not change the active worker or alter directory ACLs.
"""
from __future__ import annotations

from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import hashlib
import os
import re
import stat

JOB_ID = re.compile(r'wrk_[a-f0-9]{32}\Z')


def bind_private_root(shared_root: Path, private_root: Path | None) -> None:
    """Remember an enabled root so a lost configuration cannot hide history.

    This detects accidental configuration loss; the shared directory's ACL is
    not a trust boundary against an administrator altering this marker.
    """
    marker = root_path(shared_root) / '.knowledge-private-root.sha256'
    info = entry(marker)
    if info is not None and not stat.S_ISREG(info.st_mode):
        raise ValueError('unsafe private root marker')
    if private_root is None:
        if info is not None:
            raise RuntimeError('private job history is configured but its root is unavailable')
        return
    root = root_path(private_root)
    expected = hashlib.sha256(str(root).encode('utf-8')).hexdigest() + '\n'
    if info is None:
        try:
            with marker.open('x', encoding='ascii') as handle:
                handle.write(expected)
        except FileExistsError:
            pass
    if marker.read_text(encoding='ascii') != expected:
        raise RuntimeError('private job root does not match the retained configuration')


def entry(path: Path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
        raise ValueError('job path cannot be a link or reparse point')
    return info


def root_path(path: Path) -> Path:
    if not path.is_absolute() or path.resolve(strict=True) != path:
        raise ValueError('job root must be an absolute real path')
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
        raise ValueError('job root must be a regular directory')
    return path


def job_path(shared_root: Path, private_root: Path | None, job_id: str) -> Path:
    if not isinstance(job_id, str) or not JOB_ID.fullmatch(job_id):
        raise ValueError('invalid job id')
    shared = root_path(shared_root) / job_id
    private = root_path(private_root) / job_id if private_root is not None else None
    shared_info = entry(shared)
    private_info = entry(private) if private is not None else None
    if private_info is not None:
        if shared_info is not None or not stat.S_ISDIR(private_info.st_mode):
            raise ValueError('ambiguous or unsafe job identity')
        return private
    if shared_info is not None and not stat.S_ISDIR(shared_info.st_mode):
        raise ValueError('unsafe shared job identity')
    return shared


def create_private_job(shared_root: Path, private_root: Path, job_id: str) -> Path:
    if not isinstance(job_id, str) or not JOB_ID.fullmatch(job_id):
        raise ValueError('invalid job id')
    shared, private = root_path(shared_root), root_path(private_root)
    if shared == private or shared in private.parents or private in shared.parents:
        raise ValueError('private and shared job roots must be separate')
    if entry(shared / job_id) is not None:
        raise ValueError('job identity already exists in shared root')
    path = private / job_id
    path.mkdir(mode=0o700, exist_ok=False)
    return path


def recovery_records(shared_root: Path, private_root: Path | None) -> list[Path]:
    roots = [root_path(shared_root)]
    if private_root is not None:
        private = root_path(private_root)
        if roots[0] == private or roots[0] in private.parents or private in roots[0].parents:
            raise ValueError('private and shared job roots must be separate')
        roots.append(private)
    records = []
    ids = set()

    def inspect(parent: Path) -> Path | None:
        record = parent / 'job.json'
        try:
            record.lstat()
        except (FileNotFoundError, NotADirectoryError):
            return None
        parent_info, record_info = entry(parent), entry(record)
        if not JOB_ID.fullmatch(parent.name) or not parent_info or not stat.S_ISDIR(parent_info.st_mode) or not record_info or not stat.S_ISREG(record_info.st_mode):
            raise ValueError('ambiguous or unsafe retained job record')
        return record

    # Bound parallel metadata reads while retaining deterministic replay order.
    with ThreadPoolExecutor(max_workers=4) as pool:
        for root in roots:
            with os.scandir(root) as entries:
                parents = sorted((root / item.name for item in entries if item.name.startswith('wrk_')), key=lambda path: path.name)
            for start in range(0, len(parents), 32):
                for record in pool.map(inspect, parents[start:start + 32]):
                    if record is None:
                        continue
                    job_id = record.parent.name
                    if job_id in ids:
                        raise ValueError('ambiguous or unsafe retained job record')
                    ids.add(job_id)
                    records.append(record)
    return records


def recovery_contents(shared_root: Path, private_root: Path | None):
    """Yield validated record paths and UTF-8 contents in deterministic order.

    At most 32 paths are prefetched at once. Applying recovered records and
    starting workers remain the caller's responsibility and stay serialized.
    """
    paths = recovery_records(shared_root, private_root)
    def read(path: Path) -> str:
        try:
            return path.read_text(encoding='utf-8')
        except (OSError, ValueError) as error:
            raise RuntimeError('Worker request history is incomplete; repair the retained record before admission') from error
    with ThreadPoolExecutor(max_workers=4) as pool:
        for start in range(0, len(paths), 32):
            batch = paths[start:start + 32]
            for path, raw in zip(batch, pool.map(read, batch)):
                yield path, raw
