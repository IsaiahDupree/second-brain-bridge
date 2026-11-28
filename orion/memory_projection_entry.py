"""Build and index a pinned memory-enhanced Obsidian projection on Orion."""
import argparse,json,zipfile
from pathlib import Path
from build_index import build as build_index
from enrich_obsidian_memory import build as build_projection
from extract_vault_stage import extract


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--source-id',required=True,choices=['obsidian-memory'])
    a=p.parse_args()
    if a.output.name!='knowledge.sqlite' or a.output.exists():raise ValueError('expected new worker index output')
    with zipfile.ZipFile(__loader__.archive) as archive:pins=json.loads(archive.read('projection-pins.json'))
    artifact=a.output.parent/'obsidian-memory-projection.tar.gz'
    projected=build_projection(a.source/'base.tar',a.source/'memory.sqlite',artifact,pins['base'],pins['memory'])
    staged=a.output.parent.parent/'projection';extracted=extract(artifact,staged,projected['archive_sha256'])
    indexed=build_index(staged,a.output,a.source_id)
    if int(indexed['note_count'])!=extracted['notes']:raise ValueError('projection index count mismatch')
    with (a.output.parent/'projection-coverage.json').open('x',encoding='utf-8') as f:json.dump({'projection':projected,'projection_files':extracted['notes'],'indexed_at':indexed['indexed_at']},f)
    print(json.dumps({'counts':projected['counts'],'projection_files':extracted['notes'],'archive_sha256':projected['archive_sha256']}))


if __name__=='__main__':main()
