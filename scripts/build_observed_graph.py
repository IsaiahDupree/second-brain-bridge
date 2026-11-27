#!/usr/bin/env python3
"""Build an observed-link Obsidian Canvas from ten explicitly selected notes.

Uses the pinned upstream obsidian-second-brain graph extractor on a small private
staging copy. This is not a full-vault scan; bulk indexing belongs on Orion.
"""
import hashlib
import json
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
UPSTREAM = REPO / 'third_party/obsidian-second-brain/scripts'
PINS = {'link_graph.py':'905b243c6a27cd55e12dc9887ed997a490c01f64c6e61c0a41e71c7eb1121ba2','vault_health.py':'66142bf9244ae2fe3ef109f38c7418de6f3a5b0da0cdf3bfc859d2009a190eac','vault_scan.py':'d305ce39d5f7570009439c1a1f4cef862b6f01db2eb1e3f963a53b2a19e0d64e'}
FILES = ['Home.md','Research/_index.md','Research/technology/Second Brain Architecture/Second Brain Architecture.md','Research/technology/Second Brain Architecture/Visual Second Brain Options.md','Codex/Codex.md','Codex/Codex Directives.md','Jobs/Ingest a Source/Ingest a Source.md','Jobs/Save a Memory/Save a Memory.md','Jobs/Challenge a Plan/Challenge a Plan.md','Decisions/Decisions.md']

def main():
    root = (Path.home()/'Documents/obsidian_vault/new_vault').resolve(strict=True)
    for name, expected in PINS.items():
        if hashlib.sha256((UPSTREAM/name).read_bytes()).hexdigest() != expected:
            raise RuntimeError('Pinned upstream source changed: '+name)
    output = root/'Research/technology/Second Brain Architecture/Observed Second Brain Links.canvas'
    if output.exists(): raise FileExistsError('Refusing to overwrite existing graph')
    with tempfile.TemporaryDirectory(prefix='brain-selected-graph-') as tmp:
        stage = Path(tmp)
        for name in FILES:
            source = (root/name).resolve(strict=True)
            if root not in source.parents or not source.is_file() or source.stat().st_size > 1024*1024:
                raise ValueError('Unsafe selected note: '+name)
            dest=stage/name; dest.parent.mkdir(parents=True,exist_ok=True); shutil.copyfile(source,dest)
        proc=subprocess.run([sys.executable,str(UPSTREAM/'link_graph.py'),'--path',str(stage)],capture_output=True,text=True,timeout=30,check=True)
        graph=json.loads(proc.stdout)
    nodes=[{'id':'about','type':'text','text':'# Observed links: selected notes\nDerived from actual wikilinks in 10 selected notes by obsidian-second-brain. This is a partial graph; links outside the selection are not shown and are not necessarily missing.','x':-400,'y':-1000,'width':800,'height':160,'color':'6'}]
    id_by_path={}
    for i, n in enumerate(sorted(graph['nodes'],key=lambda n:(-n['degree'],n['path']))):
        path=n['path'];
        if path not in FILES: raise ValueError('Unexpected scanner path')
        ident=hashlib.sha256(path.encode()).hexdigest()[:16]; id_by_path[path]=ident
        angle=2*math.pi*i/len(graph['nodes']); x=round(850*math.cos(angle)); y=round(650*math.sin(angle))
        nodes.append({'id':ident,'type':'file','file':path,'x':x,'y':y,'width':300,'height':180})
    edges=[]
    for e in graph['edges']:
        if e['from'] not in id_by_path or e['to'] not in id_by_path: raise ValueError('Unexpected edge endpoint')
        ident=hashlib.sha256((e['from']+'\0'+e['to']).encode()).hexdigest()[:16]
        edges.append({'id':ident,'fromNode':id_by_path[e['from']],'toNode':id_by_path[e['to']]})
    with output.open('x',encoding='utf8') as f: json.dump({'nodes':nodes,'edges':edges},f,indent=2,ensure_ascii=False); f.write('\n')
    print(json.dumps({'output':str(output),'source_revision':'bca5961e4b60eefd90a6e0c0f44cf3fe9aaf3cbc','selected_notes':len(FILES),'observed_edges':len(edges),'scope':'selected_notes_only'}))

if __name__=='__main__': main()
