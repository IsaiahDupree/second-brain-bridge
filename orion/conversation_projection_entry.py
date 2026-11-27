"""Build and index a pinned private conversation-enhanced Obsidian projection."""
import argparse
import json
from pathlib import Path
import zipfile

from build_index import build as build_index
from enrich_obsidian_conversations import build as build_projection
from extract_vault_stage import extract


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--source-id',required=True,choices=['obsidian-conversations'])
    a=p.parse_args()
    if a.output.name!='knowledge.sqlite' or a.output.exists():raise ValueError('expected new worker index output')
    with zipfile.ZipFile(__loader__.archive) as archive:
        pins=json.loads(archive.read('projection-pins.json'))
    paths={k:a.source/(k+'.'+('tar' if k=='base' else 'sqlite')) for k in ('base','chat','mac','orion')}
    artifact=a.output.parent/'obsidian-projection.tar'
    projected=build_projection(paths['base'],paths['chat'],paths['mac'],paths['orion'],artifact,pins)
    staged=a.output.parent.parent/'projection'
    extracted=extract(artifact,staged,projected['archive_sha256'])
    indexed=build_index(staged,a.output,a.source_id)
    if int(indexed['note_count']) != extracted['notes']:raise ValueError('projection index count mismatch')
    summary={'projection':projected,'projection_files':extracted['notes'],'indexed_at':indexed['indexed_at']}
    with (a.output.parent/'projection-coverage.json').open('x',encoding='utf-8') as f:json.dump(summary,f)
    print(json.dumps({'counts':projected['counts'],'projection_files':extracted['notes'],'archive_sha256':projected['archive_sha256']}))


if __name__=='__main__':main()
