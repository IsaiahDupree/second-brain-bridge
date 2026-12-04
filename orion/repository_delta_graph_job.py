#!/usr/bin/env python3
"""Build compact Obsidian project nodes for verified repository batches."""
import argparse,datetime,hashlib,io,json,re,tarfile,zipfile
from pathlib import Path,PurePosixPath
from build_index import build as build_index
from enrich_obsidian_conversations import clean
from enrich_obsidian_repositories import checked_batch,display
from extract_vault_stage import extract

ROOT=Path('C:/Users/Isaia/AppData/Local/SecondBrainOrion/private/claude-indexing-20261127')
HEX=re.compile(r'[a-f0-9]{64}\Z')

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--source-id',required=True,choices=['repository-delta-graph']);a=p.parse_args()
    if a.output.name!='knowledge.sqlite' or a.output.exists():raise ValueError('new output required')
    with zipfile.ZipFile(__loader__.archive) as z:pins=json.loads(z.read('pins.json'))
    regfile=a.source/'registrations.json'
    if sha(regfile)!=pins['registrations']:raise ValueError('registration pin mismatch')
    regs=json.loads(regfile.read_text(encoding='utf8'))
    if not isinstance(regs,list) or not 1<=len(regs)<=20 or len({r['source_id'] for r in regs})!=len(regs) or len({r['source_project_inventory_sha256'] for r in regs})!=1:raise ValueError('invalid registrations')
    groups={};seen=set();records=0;latest=None;batches=[]
    for reg in regs:
        batch=int(reg['source_id'].removeprefix('orion-repos-'));batches.append(batch)
        for b,identifier,rel,original,staged,indexed_at,recovered in checked_batch(ROOT,reg):
            if b!=batch or rel.casefold() in seen:raise ValueError('duplicate source')
            seen.add(rel.casefold());project=rel.split('/',1)[0] if '/' in rel else '(root files)'
            groups.setdefault(project,[]).append((rel,identifier,b,recovered));records+=1
            dt=datetime.datetime.fromisoformat(indexed_at.replace('Z','+00:00'))
            if dt.utcoffset() is None:raise ValueError('index timestamp lacks timezone')
            dt=dt.astimezone(datetime.timezone.utc)
            if latest is None or dt>latest:latest=dt
            if records>40000:raise ValueError('delta exceeds record bound')
    if not records or latest is None:raise ValueError('empty repository delta')
    prefix='Second Brain Projection/Repository Update '+latest.strftime('%Y%m%d-%H%M%S');hub=prefix+'/Repository Update'
    entries={};hub_lines=['# Repository Update','','Dated, filtered Orion repository snapshots. Project-folder edges represent recorded membership; source files are not copied into these graph notes.','',f'{records} indexed file references across {len(groups)} project folders. Excluded files and other sources are not represented.','','[[Second Brain Projection/Repository Snapshots/Repository Snapshots|Earlier repository graph]]','']
    for project,items in sorted(groups.items(),key=lambda x:x[0].casefold()):
        name=prefix+'/Projects/Repository '+clean(project,45)+' '+hashlib.sha256(project.encode()).hexdigest()[:16]
        hub_lines.append(f'- [[{name}|{display(project)}]]')
        body=['# Repository '+display(project),'',f'{len(items)} dated, filtered indexed source references. Membership is not a semantic relationship.','','[['+hub+'|Repository Update]]','','## Indexed sources','']
        for rel,identifier,batch,recovered in sorted(items,key=lambda x:x[0].casefold()):
            label=display(rel);suffix=' · recovered partial' if recovered else ''
            body.append(f'- [{label}](http://127.0.0.1:8842/?repository_file={identifier}&batch={batch}){suffix}')
        data=('\n'.join(body)+'\n').encode('utf8')
        if len(data)>4*1024*1024:raise ValueError('project note exceeds limit')
        entries[name+'.md']=data
    entries[hub+'.md']=('\n'.join(hub_lines)+'\n').encode('utf8')
    artifact=a.output.parent/'repository-delta-graph.tar.gz';manifest=hashlib.sha256()
    with artifact.open('xb') as f:
        with tarfile.open(fileobj=f,mode='w:gz') as tar:
            for name,data in sorted(entries.items()):
                info=tarfile.TarInfo(name);info.mode=0o600;info.size=len(data);info.mtime=int(latest.timestamp());tar.addfile(info,io.BytesIO(data));manifest.update(json.dumps([name,hashlib.sha256(data).hexdigest()],ensure_ascii=False,separators=(',',':')).encode()+b'\n')
    archive_sha=sha(artifact);staged=a.output.parent.parent/'repository-delta-index-source';extracted=extract(artifact,staged,archive_sha);indexed=build_index(staged,a.output,a.source_id)
    if extracted['notes']!=len(entries) or int(indexed['note_count'])!=len(entries):raise ValueError('graph index mismatch')
    result={'format':'repository-delta-graph-v1','prefix':prefix,'indexed_at':latest.isoformat().replace('+00:00','Z'),'registrations_sha256':pins['registrations'],'batches':sorted(batches),'source_records':records,'projects':len(groups),'graph_files':len(entries),'archive_sha256':archive_sha,'graph_manifest_sha256':manifest.hexdigest(),'coverage':'filtered_folder_membership_and_source_links_not_semantic_edges'}
    with (a.output.parent/'repository-delta-graph-coverage.json').open('x',encoding='utf8') as f:json.dump(result,f,sort_keys=True);f.write('\n')
    print(json.dumps(result),flush=True)

if __name__=='__main__':main()
