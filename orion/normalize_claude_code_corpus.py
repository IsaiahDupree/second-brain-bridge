#!/usr/bin/env python3
"""Normalize a bounded local Claude Code project tree on Orion.

Inputs remain private and are never printed. Each successful output is a dated
snapshot of recorded user/assistant text, not Claude.ai hosted conversation
history. Tool payloads and thinking are deliberately omitted by the adapter.
"""
from __future__ import annotations
import argparse, hashlib, json, os, re, stat
from pathlib import Path
from normalize_claude_code import normalize
from normalize_claude_code_parts import normalize_parts

MAX_SESSIONS=5000
SESSION=re.compile(r'[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}\.jsonl\Z')

def collect(root:Path):
    if not root.is_absolute() or root.is_symlink() or not root.is_dir():
        raise ValueError('source root must be a real absolute directory')
    files=[]; skipped_links=0
    for current,dirs,names in os.walk(root,followlinks=False):
        base=Path(current);dirs.sort();names.sort()
        for name in list(dirs):
            p=base/name;st=p.lstat()
            if stat.S_ISLNK(st.st_mode) or getattr(st,'st_file_attributes',0)&0x400:
                dirs.remove(name);skipped_links+=1
        for name in names:
            if not SESSION.fullmatch(name):continue
            p=base/name;st=p.lstat()
            if stat.S_ISLNK(st.st_mode) or getattr(st,'st_file_attributes',0)&0x400:
                skipped_links+=1;continue
            if stat.S_ISREG(st.st_mode): files.append(p)
            if len(files)>MAX_SESSIONS:raise ValueError('session count exceeds bound')
    return files,skipped_links

def run(source_root:Path, output:Path, machine:str, report:Path, chunked:bool=False)->dict:
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,20}',machine):raise ValueError('invalid machine label')
    if not output.is_absolute() or output.exists() or not output.parent.is_dir() or output.parent.is_symlink():raise ValueError('output must be new within an existing private directory')
    if not report.is_absolute() or report.exists() or not report.parent.is_dir():raise ValueError('report must be a new private file')
    files,skipped_links=collect(source_root)
    output.mkdir(mode=0o700); records=[]
    for source in files:
        rel=source.relative_to(source_root).as_posix()
        key=hashlib.sha256((machine+'\0'+rel).encode()).hexdigest()[:24]
        out=output/(machine+'-'+key+'.md')
        try:
            if chunked:
                result=normalize_parts(source,output,machine,rel)
                records.append({'source_relative_path':rel,'notes':result['notes'],'status':'indexed',
                                'messages':result['messages'],'source_sha256':result['source_sha256'],
                                'nul_replacements':result['nul_replacements'],'parts':result['parts']})
                continue
            result=normalize(source,out)
            body=out.read_text(encoding='utf-8')
            info={'machine':machine,'source_relative_path':rel,'source_sha256':result['source_sha256'],'coverage':result['coverage'],'source_type':result['source_type']}
            metadata=json.dumps(info,ensure_ascii=True,separators=(',',':')).replace('`','\\u0060')
            body=body.replace('# Claude Code session\n',f'# Claude Code session {machine} {key}\n\nMetadata: `{metadata}`\n',1)
            if len(body.encode('utf-8'))>4*1024*1024:raise ValueError('normalized session exceeds index note size limit')
            out.write_text(body,encoding='utf-8')
            records.append({'source_relative_path':rel,'note':out.name,'status':'indexed','messages':result['messages'],'source_sha256':result['source_sha256']})
        except (OSError,ValueError,RuntimeError) as error:
            out.unlink(missing_ok=True)
            if isinstance(error,FileNotFoundError): reason='source_disappeared'
            elif isinstance(error,PermissionError): reason='permission_denied'
            elif 'changed during normalization' in str(error): reason='source_changed'
            elif 'no conversational text' in str(error): reason='no_conversation_text'
            elif 'exceeds' in str(error): reason='size_limit'
            elif 'invalid JSON' in str(error): reason='invalid_json'
            else:reason='unreadable_or_unsupported'
            records.append({'source_relative_path':rel,'status':'skipped','reason':reason})
    counts={'discovered':len(files),'indexed':sum(x['status']=='indexed' for x in records),'messages':sum(x.get('messages',0) for x in records),'skipped':sum(x['status']=='skipped' for x in records),'skipped_links':skipped_links}
    if chunked:
        counts['parts']=sum(x.get('parts',0) for x in records)
        counts['nul_replacements']=sum(x.get('nul_replacements',0) for x in records)
    fd=os.open(report,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump({'machine':machine,'source_root':str(source_root),'counts':counts,'records':records},f,ensure_ascii=True,indent=2)
    return {'machine':machine,'counts':counts,'coverage':'claude_code_local_jsonl_text_only_not_hosted_chats'}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source-root',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--report',type=Path,required=True);p.add_argument('--machine',required=True);p.add_argument('--chunked',action='store_true')
    a=p.parse_args();print(json.dumps(run(a.source_root,a.output,a.machine,a.report,a.chunked)))
