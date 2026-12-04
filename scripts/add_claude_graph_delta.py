#!/usr/bin/env python3
"""Add new Claude Code sessions to an existing Obsidian graph, without replacement."""
import argparse,datetime,hashlib,json,os,re,shutil,sqlite3,stat,tempfile
from pathlib import Path
from run_orion_memory_graph import private_dir,rename_exclusive

HEX=re.compile(r'[a-f0-9]{64}\Z');PART=re.compile(r'mac-([a-f0-9]{24})-part-(\d{5})\.md\Z')

def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()

def snapshot(root,sha):
    if not HEX.fullmatch(sha):raise ValueError('invalid snapshot hash')
    p=root/f'claude-code-mac-{sha}.sqlite';st=p.lstat()
    if not stat.S_ISREG(st.st_mode) or p.is_symlink() or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_size>64*1024*1024 or digest(p)!=sha:raise ValueError('unsafe snapshot')
    db=sqlite3.connect(f'file:{p.as_posix()}?mode=ro',uri=True)
    meta=dict(db.execute('SELECT key,value FROM metadata'))
    if db.execute('PRAGMA quick_check').fetchone()!=('ok',) or meta.get('source_id')!='claude-code-mac' or meta.get('format')!='orion-fts-v1':db.close();raise ValueError('invalid snapshot')
    return db,meta

def clean(value,limit):
    value=' '.join(re.sub(r'[^A-Za-z0-9 _.-]+',' ',value).split()).strip(' .')
    return value[:limit].strip(' .') or 'Untitled'

def build(previous,fixture=False):
    app=Path.home()/'Library/Application Support/SecondBrainBridge';root=app/'orion-snapshots';parent=app/'projections';private_dir(app);private_dir(root);private_dir(parent)
    manifest=root/'claude-code-mac-current.json';s=manifest.lstat()
    if not stat.S_ISREG(s.st_mode) or manifest.is_symlink() or s.st_uid!=os.getuid() or s.st_mode&0o077 or s.st_size>16384:raise ValueError('unsafe registration')
    raw=manifest.read_bytes();reg=json.loads(raw);current=reg.get('sha256','')
    if not HEX.fullmatch(current) or reg.get('source_id')!='claude-code-mac' or reg.get('file')!='claude-code-mac-'+current+'.sqlite' or previous==current:raise ValueError('invalid registration')
    old,oldmeta=snapshot(root,previous);new,meta=snapshot(root,current)
    try:
        def sessions(db,metadata):
            result={};count=0
            for (rel,) in db.execute('SELECT rel FROM notes ORDER BY rel'):
                match=PART.fullmatch(rel or '')
                if not match:raise ValueError('invalid session part')
                key=match.group(1);result.setdefault(key,[]).append(rel);count+=1
            if count!=int(metadata['note_count']):raise ValueError('index count mismatch')
            return result
        before=sessions(old,oldmeta);after=sessions(new,meta)
        if not set(before).issubset(after):raise ValueError('previous session disappeared')
        added=sorted(set(after)-set(before))
        if not added or len(added)>100:raise ValueError('delta must contain 1–100 sessions')
        timestamp=datetime.datetime.fromisoformat(meta['indexed_at'].replace('Z','+00:00'))
        if timestamp.utcoffset() is None:raise ValueError('index timestamp lacks timezone')
        stamp=timestamp.astimezone(datetime.timezone.utc).strftime('%Y%m%d-%H%M%S')
        prefix=f'Second Brain Projection/Claude Code Update {stamp}';hub=prefix+'/Claude Code Update'
        actual=parent/'Obsidian-20261130-overview-v4';private_dir(actual)
        generated={};groups={};hub_lines=['# Claude Code Update','','Dated local Claude Code snapshot. Session membership is derived from source folders; conversation text remains in the indexed snapshot.','',f'Indexed: {meta["indexed_at"]}. Current snapshot: {len(after)} sessions; this layer adds {len(added)} new sessions.','', '[[Second Brain Projection/Conversations/Claude Code Mac|Earlier Claude Code session graph]]','']
        for key in added:
            first=f'mac-{key}-part-00001.md'
            if first not in after[key]:raise ValueError('missing first session part')
            row=new.execute('SELECT substr(text,1,8192) FROM notes WHERE rel=?',(first,)).fetchone();m=re.search(r'^Metadata: `(.+)`\r?$',row[0] if row else '',re.M)
            if not m:raise ValueError('session metadata missing')
            source=json.loads(m.group(1));path=source.get('source_relative_path');parts=source.get('parts')
            if source.get('machine')!='mac' or source.get('source_type')!='claude_code_jsonl' or source.get('session_id')!=key or source.get('part')!=1 or not HEX.fullmatch(source.get('source_sha256','')) or type(parts)!=int or parts!=len(after[key]) or not isinstance(path,str) or len(path)>1000 or any(x in ('','.','..') or '\\' in x for x in path.split('/')):raise ValueError('invalid session provenance')
            if after[key]!=[f'mac-{key}-part-{i:05d}.md' for i in range(1,parts+1)]:raise ValueError('nonsequential session parts')
            group=path.split('/')[0] if '/' in path else 'root';gid=hashlib.sha256(('mac\0'+group).encode()).hexdigest()[:12]
            old_project=f'Second Brain Projection/Conversations/Projects/mac {clean(group,60)} {gid}'
            if (actual/(old_project+'.md')).is_file() and not (actual/(old_project+'.md')).is_symlink():project=old_project
            else:
                project=prefix+f'/Projects/mac {clean(group,60)} {gid}'
                groups[project]=f'# {clean(group,60)}\n\nProject-folder membership from a dated Claude Code snapshot.\n\n[[{hub}|Claude Code Update]]\n'
            name=f'{prefix}/Sessions/Mac {clean(group,50)} {key}';title=f'Mac {clean(group,50)} {key}'
            body=f'# {title}\n\nLocal Claude Code session snapshot. Recorded project-folder membership is not a semantic relationship. Tool output, thinking and hosted Claude.ai chats are excluded.\n\nIndexed: {meta["indexed_at"]}. Source SHA-256: `{source["source_sha256"]}`. Parts: {parts}.\n\n[Read the indexed session](http://127.0.0.1:8842/?session={first[:-3]})\n\n[[{hub}|Claude Code Update]]\n[[{project}|Project sessions]]\n'
            generated[name+'.md']=body;hub_lines.append(f'- [[{name}|{title}]]')
        generated.update({k+'.md':v for k,v in groups.items()});generated[hub+'.md']='\n'.join(hub_lines)+'\n'
        stage=Path(tempfile.mkdtemp(prefix='.claude-graph-delta-',dir=parent)).resolve()
        try:
            for rel,body in generated.items():
                out=stage/rel;out.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
                with out.open('x',encoding='utf8') as f:f.write(body)
                out.chmod(0o600)
            if manifest.read_bytes()!=raw or digest(root/f'claude-code-mac-{current}.sqlite')!=current:raise ValueError('source changed during projection')
            if fixture:
                vault=stage/'fixture-vault';vault.mkdir(mode=0o700);(vault/'Second Brain Projection').mkdir(mode=0o700)
            else:vault=actual
            dest=vault/'Second Brain Projection';st=dest.lstat()
            if not stat.S_ISDIR(st.st_mode) or dest.is_symlink() or st.st_uid!=os.getuid():raise ValueError('unsafe destination')
            rename_exclusive(stage/prefix,vault/prefix)
            return {'fixture':fixture,'prefix':prefix,'previous_sessions':len(before),'current_sessions':len(after),'added_sessions':len(added),'new_project_hubs':len(groups),'graph_files':len(generated),'indexed_at':meta['indexed_at'],'source_sha256':current}
        finally:shutil.rmtree(stage)
    finally:old.close();new.close()

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--previous-sha256',required=True);p.add_argument('--fixture',action='store_true');a=p.parse_args();print(json.dumps(build(a.previous_sha256,a.fixture)))
