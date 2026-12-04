#!/usr/bin/env python3
"""Build a dated, additive Obsidian memory layer from a pinned Orion index."""
import argparse
import datetime
import hashlib
import io
import json
from pathlib import Path
import tarfile
import zipfile

from build_index import build as build_index
from extract_vault_stage import extract
from refresh_memory_projection import build as build_projection, PREFIX


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--source-id',required=True,choices=['memory-graph-refresh'])
    a=p.parse_args()
    if a.output.name!='knowledge.sqlite' or a.output.exists():raise ValueError('new worker index required')
    with zipfile.ZipFile(__loader__.archive) as archive:pins=json.loads(archive.read('graph-pins.json'))
    full=a.output.parent/'full-memory-projection.tar.gz'
    result=build_projection(a.source/'base.tar.gz',a.source/'memory.sqlite',full,pins['base'],pins['memory'])
    timestamp=datetime.datetime.fromisoformat(result['indexed_at'].replace('Z','+00:00'))
    if timestamp.utcoffset() is None:raise ValueError('index timestamp lacks timezone')
    suffix=timestamp.astimezone(datetime.timezone.utc).strftime('%Y%m%d-%H%M%S')
    new_prefix=f'Second Brain Projection/Memory Snapshot {suffix}'
    overlay=a.output.parent/'memory-graph-overlay.tar.gz';manifest=hashlib.sha256();count=0
    with tarfile.open(full,'r:gz') as source,overlay.open('xb') as raw:
        with tarfile.open(fileobj=raw,mode='w:gz') as target:
            for entry in source:
                if not entry.isfile() or not entry.name.startswith(PREFIX+'/'):continue
                stream=source.extractfile(entry)
                if stream is None:raise ValueError('missing graph file')
                body=stream.read(4*1024*1024+1)
                if len(body)!=entry.size or len(body)>4*1024*1024:raise ValueError('invalid graph file size')
                name=new_prefix+entry.name[len(PREFIX):]
                body=body.replace(PREFIX.encode(),new_prefix.encode()).replace(b'[Read this snapshot note]',b'[Read current indexed note]')
                info=tarfile.TarInfo(name);info.size=len(body);info.mode=0o600;info.mtime=entry.mtime
                target.addfile(info,io.BytesIO(body));manifest.update(json.dumps([name,hashlib.sha256(body).hexdigest()],ensure_ascii=False,separators=(',',':')).encode()+b'\n');count+=1
    if count!=result['counts']['memory_nodes']+result['counts']['folder_hubs']+1:raise ValueError('overlay coverage mismatch')
    overlay_sha=hashlib.sha256(overlay.read_bytes()).hexdigest()
    staged=a.output.parent.parent/'overlay-index-source';extracted=extract(overlay,staged,overlay_sha)
    indexed=build_index(staged,a.output,a.source_id)
    if extracted['notes']!=count or int(indexed['note_count'])!=count:raise ValueError('overlay index mismatch')
    coverage={'format':'memory-graph-overlay-v1','prefix':new_prefix,'memory_index_sha256':pins['memory'],
              'base_sha256':pins['base'],'indexed_at':result['indexed_at'],'counts':result['counts'],
              'overlay_files':count,'overlay_sha256':overlay_sha,'manifest_sha256':manifest.hexdigest(),
              'coverage':'dated_filtered_syntactic_memory_links'}
    with (a.output.parent/'memory-graph-coverage.json').open('x',encoding='utf8') as f:json.dump(coverage,f,sort_keys=True);f.write('\n')
    print(json.dumps(coverage),flush=True)


if __name__=='__main__':main()
