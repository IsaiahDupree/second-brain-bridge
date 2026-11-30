#!/usr/bin/env python3
"""Create an honestly labeled hub-only view of a verified Orion projection.

This is an optional lightweight companion to the complete generated projection;
it does not claim the omitted source-file notes are nodes in this vault. Run
on Orion, beneath a private, access-checked directory.
"""
import argparse
from collections import Counter
import hashlib
import io
import json
from pathlib import Path
import re
import tarfile
import time

from enrich_obsidian_repositories import PREFIX, MAX_TOTAL, base_entries, checked_file
from enrich_obsidian_conversations import sha


def build(source: Path, source_sha256: str, output: Path) -> dict:
    checked_file(source, source_sha256, MAX_TOTAL)
    if not output.is_absolute() or output.exists() or output.parent.is_symlink() or not output.parent.is_dir():
        raise ValueError('output must be new beneath a real directory')
    entries = base_entries(source)
    if sha(source) != source_sha256:
        raise ValueError('source changed during overview creation')
    file_prefix = PREFIX + '/Files/'
    hub_prefix = PREFIX + '/Projects/'
    file_names = {name for name in entries if name.startswith(file_prefix) and name.endswith('.md')}
    hubs = [name for name in entries if name.startswith(hub_prefix) and name.endswith('.md')]
    if not file_names or not hubs or PREFIX + '/Repository Snapshots.md' not in entries:
        raise ValueError('repository projection is incomplete')
    linked = Counter()
    for name in hubs:
        folder = re.search(r' ([a-f0-9]{16})\.md\Z', name)
        if not folder:
            raise ValueError('invalid repository hub identity')
        lines = entries[name].decode('utf-8', 'strict').splitlines()
        prefix, children = [], []
        for line in lines:
            if line.startswith('- [[' + file_prefix) and line.endswith(']]'):
                target = line[4:-2] + '.md'
                if target not in file_names:
                    raise ValueError('hub references missing repository file')
                children.append(target)
            else:
                prefix.append(line)
        if not children:
            raise ValueError('repository hub has no file members')
        linked.update(children)
        prefix += ['', f'{len(children):,} indexed source-file notes belong to this folder in the full Orion projection.',
                   'Those file notes are omitted from this lightweight overview vault. '
                   'Use the Second Brain Workbench to search and read the registered source snapshots.',
                   '', f'[Browse indexed files](http://127.0.0.1:8842/?repository={folder.group(1)})']
        entries[name] = ('\n'.join(prefix) + '\n').encode('utf-8')
    if set(linked) != file_names or any(count != 1 for count in linked.values()):
        raise ValueError('repository membership is incomplete or duplicated')
    for name in file_names:
        del entries[name]
    summary = (f'\n## Lightweight overview coverage\n\n'
               f'This overview includes {len(hubs):,} repository folder hubs. '
               f'The full Orion projection contains {len(file_names):,} repository file notes; '
               'those file notes are not in this overview vault. '
               'All repository content is dated, filtered, and may include interrupted partial snapshots.\n')
    entries[PREFIX + '/Repository Snapshots.md'] += summary.encode('utf-8')
    digest = hashlib.sha256()
    created = False
    try:
        with output.open('xb') as stream:
            created = True
            with tarfile.open(fileobj=stream, mode='w:gz') as archive:
                for name, data in sorted(entries.items()):
                    info = tarfile.TarInfo(name); info.size = len(data); info.mode = 0o600; info.mtime = int(time.time())
                    archive.addfile(info, io.BytesIO(data))
                    digest.update(json.dumps([name, hashlib.sha256(data).hexdigest()], ensure_ascii=False, separators=(',', ':')).encode() + b'\n')
    except BaseException:
        if created: output.unlink(missing_ok=True)
        raise
    return {'overview_files': len(entries), 'repository_hubs': len(hubs),
            'omitted_repository_file_notes': len(file_names), 'manifest_sha256': digest.hexdigest(),
            'archive_sha256': sha(output), 'coverage': 'hub_only_overview_not_full_graph', 'output': str(output)}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--source-sha256', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.source, args.source_sha256, args.output)), flush=True)
