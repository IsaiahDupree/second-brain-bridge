#!/usr/bin/env python3
"""Build an Orion-only folder/file lookup from a pinned Obsidian projection."""
import argparse
from collections import Counter
import hashlib
import html
import json
import os
from pathlib import Path
import re
import sqlite3

from enrich_obsidian_repositories import PREFIX, MAX_TOTAL, base_entries, checked_file, valid_source_path
from enrich_obsidian_conversations import sha

FILE_PREFIX = PREFIX + '/Files/'
HUB_PREFIX = PREFIX + '/Projects/'
URL = re.compile(r'^- \[Read the indexed snapshot\]\(http://127\.0\.0\.1:8842/api/orion-repository-note\?id=([a-f0-9]{64})&batch=(0|[1-9][0-9]{0,5})\)$', re.M)
PATH = re.compile(r'^- Source path: <code>(.*?)</code>$', re.M)
HUB = re.compile(r'^- \[\[(' + re.escape(HUB_PREFIX) + r'[^\n]+)\|Repository folder\]\]$', re.M)


def build(source: Path, source_sha256: str, output: Path) -> dict:
    checked_file(source, source_sha256, MAX_TOTAL)
    if not output.is_absolute() or output.exists() or output.parent.is_symlink() or not output.parent.is_dir():
        raise ValueError('output must be new beneath a real directory')
    entries = base_entries(source)
    if sha(source) != source_sha256:
        raise ValueError('source changed during indexing')
    files = {k: v for k, v in entries.items() if k.startswith(FILE_PREFIX) and k.endswith('.md')}
    hubs = {k: v for k, v in entries.items() if k.startswith(HUB_PREFIX) and k.endswith('.md')}
    if not files or not hubs:
        raise ValueError('missing repository graph')
    linked = Counter()
    for body in hubs.values():
        for line in body.decode('utf-8', 'strict').splitlines():
            if line.startswith('- [[' + FILE_PREFIX) and line.endswith(']]'):
                linked[line[4:-2] + '.md'] += 1
    if set(linked) != set(files) or any(v != 1 for v in linked.values()):
        raise ValueError('repository hub membership mismatch')
    fd = os.open(output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600); os.close(fd)
    try:
        db = sqlite3.connect(output)
        try:
            db.executescript('''CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE folders(id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE, hub_path TEXT NOT NULL UNIQUE);
                CREATE TABLE files(folder_id TEXT NOT NULL, source_path TEXT NOT NULL UNIQUE,
                    id TEXT NOT NULL, batch INTEGER NOT NULL, coverage TEXT NOT NULL,
                    PRIMARY KEY(batch,id), FOREIGN KEY(folder_id) REFERENCES folders(id));
                CREATE INDEX files_by_folder ON files(folder_id,source_path);''')
            folders = {}
            for name, raw in sorted(files.items()):
                body = raw.decode('utf-8', 'strict')
                match_path, match_url, match_hub = PATH.search(body), URL.search(body), HUB.search(body)
                if not (match_path and match_url and match_hub): raise ValueError('invalid repository file node')
                rel = json.loads('"' + html.unescape(match_path.group(1)) + '"')
                if not valid_source_path(rel): raise ValueError('invalid source path')
                folder = rel.split('/', 1)[0] if '/' in rel else '(root files)'
                folder_id = hashlib.sha256(folder.encode()).hexdigest()[:16]
                hub_path = match_hub.group(1) + '.md'
                if hub_path not in hubs or not hub_path.endswith(' ' + folder_id + '.md'):
                    raise ValueError('file hub identity mismatch')
                identity = (folder, hub_path)
                if folder_id in folders and folders[folder_id] != identity: raise ValueError('folder identity collision')
                if folder_id not in folders:
                    db.execute('INSERT INTO folders VALUES (?,?,?)', (folder_id, folder, hub_path)); folders[folder_id] = identity
                coverage = 'recovered_partial_interrupted_repository_stage' if 'Dated, recovered partial interrupted Orion repository snapshot' in body else 'filtered_orion_coding_batch_snapshot'
                identifier, batch = match_url.groups()
                if int(batch) > 100000 or not name.endswith(' ' + identifier[:24] + '.md'):
                    raise ValueError('file identity mismatch')
                db.execute('INSERT INTO files VALUES (?,?,?,?,?)', (folder_id, rel, identifier, int(batch), coverage))
            if len(folders) != len(hubs): raise ValueError('unmatched repository hub')
            db.executemany('INSERT INTO metadata VALUES (?,?)', [('format','repository-browser-v1'),('projection_sha256',source_sha256),('file_count',str(len(files))),('folder_count',str(len(folders)))])
            db.commit()
            if db.execute('PRAGMA integrity_check').fetchone() != ('ok',): raise ValueError('database integrity failure')
        finally: db.close()
        return {'format':'repository-browser-v1','files':len(files),'folders':len(folders),
                'projection_sha256':source_sha256,'sha256':sha(output),'output':str(output)}
    except BaseException:
        output.unlink(missing_ok=True)
        raise


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,required=True); parser.add_argument('--source-sha256',required=True)
    parser.add_argument('--output',type=Path,required=True)
    a=parser.parse_args(); print(json.dumps(build(a.source,a.source_sha256,a.output)),flush=True)
