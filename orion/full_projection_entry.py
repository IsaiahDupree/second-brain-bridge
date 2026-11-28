"""Build and index a source-pinned conversation and memory graph on Orion."""
import argparse
import json
from pathlib import Path
import zipfile

from build_index import build as build_index
from enrich_obsidian_conversations import build as conversations
from enrich_obsidian_memory import build as memory
from extract_vault_stage import extract


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--source-id', required=True, choices=['obsidian-full'])
    a = p.parse_args()
    if a.output.name != 'knowledge.sqlite' or a.output.exists():
        raise ValueError('expected new worker index output')
    with zipfile.ZipFile(__loader__.archive) as z:
        pins = json.loads(z.read('projection-pins.json'))
    paths = {k: a.source / (k + ('.tar' if k == 'base' else '.sqlite')) for k in pins}
    temporary = a.output.parent.parent / 'conversation-projection.tar'
    conv = conversations(paths['base'], paths['chat'], paths['mac'], paths['orion'], temporary,
                         {k: pins[k] for k in ('base', 'chat', 'mac', 'orion')})
    artifact = a.output.parent / 'obsidian-full-projection.tar.gz'
    full = memory(temporary, paths['memory'], artifact, conv['archive_sha256'], pins['memory'])
    staged = a.output.parent.parent / 'projection'
    extracted = extract(artifact, staged, full['archive_sha256'])
    indexed = build_index(staged, a.output, a.source_id)
    if int(indexed['note_count']) != extracted['notes']:
        raise ValueError('projection index count mismatch')
    summary = {'projection': full, 'conversation_counts': conv['counts'],
               'projection_files': extracted['notes'], 'indexed_at': indexed['indexed_at']}
    with (a.output.parent / 'projection-coverage.json').open('x', encoding='utf-8') as f:
        json.dump(summary, f)
    print(json.dumps({'conversation_counts': conv['counts'], 'memory_counts': full['counts'],
                      'projection_files': extracted['notes'], 'archive_sha256': full['archive_sha256']}))


if __name__ == '__main__':
    main()
