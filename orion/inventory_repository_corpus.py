#!/usr/bin/env python3
"""Bounded Orion inventory for a future private, source-linked corpus index.

Only aggregate counts are emitted. It never reads file contents, copies files,
or changes the source tree. Run the real inventory as a supervised Orion job.
"""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import time

EXTENSIONS={'.md','.markdown','.txt','.py','.js','.mjs','.cjs','.ts','.tsx','.jsx','.swift','.c','.cpp','.h','.hpp','.ino','.rs','.go','.sh','.ps1'}
EXCLUDED_DIRS={'node_modules','vendor','dist','build','target','venv','env','__pycache__','coverage','deriveddata','pods','third_party','third-party','bower_components'}
# Inspected bundled Python/Git runtimes and model cache, not authored project
# source. Exact relative paths keep similarly named project folders visible.
EXCLUDED_RELATIVE={'AutoLofi_2/webui_forge_cu121_torch231/system'}
SENSITIVE=re.compile(r'(?:^|[._-])(?:env|secret|credential|password|passwd|token|api[_-]?key|private[_-]?key|keychain)(?:[._-]|$)',re.I)
MAX_FILE=512*1024
MAX_VISITED=500000


def is_environment_directory(name:str)->bool:
    """Recognize common named environments; this is not a complete classifier."""
    return name.casefold().startswith('venv_')


def inventory(root:Path,timeout=180,start=0,max_projects=25):
    if not root.is_absolute() or root.is_symlink() or not root.is_dir() or root.resolve(strict=True)!=root:
        raise ValueError('source root must be an absolute real directory')
    if type(start) is not int or start<0 or type(max_projects) is not int or not 1<=max_projects<=50 or type(timeout) is not int or not 5<=timeout<=3600:raise ValueError('invalid inventory bounds')
    end=time.monotonic()+timeout
    totals=Counter();extensions=Counter();projects=0;git_projects=0;timed_out=False
    all_projects=[p for p in sorted(root.iterdir(),key=lambda p:(p.name.casefold(),p.name)) if not p.name.startswith('.') and not p.is_symlink() and p.is_dir()]
    if start>len(all_projects):raise ValueError('start exceeds project inventory')
    project_hash=hashlib.sha256(json.dumps([p.name for p in all_projects],ensure_ascii=True,separators=(',',':')).encode()).hexdigest()
    for project in all_projects[start:start+max_projects]:
        local=Counter();local_extensions=Counter();incomplete=False
        def error(_):local['inaccessible_directories']+=1
        if time.monotonic()>end:timed_out=True;break
        for directory,dirs,files in os.walk(project,topdown=True,followlinks=False,onerror=error):
            if time.monotonic()>end:timed_out=True;incomplete=True;break
            base=Path(directory);kept=[]
            for name in dirs:
                path=base/name
                if path.relative_to(root).as_posix() in EXCLUDED_RELATIVE:local['excluded_runtime_directories']+=1
                elif name.startswith('.') or name.casefold() in EXCLUDED_DIRS or is_environment_directory(name) or path.is_symlink():local['excluded_directories']+=1
                else:kept.append(name)
            dirs[:]=kept
            for name in files:
                local['visited_files']+=1
                if totals['visited_files']+local['visited_files']>MAX_VISITED:raise ValueError('inventory exceeds file bound')
                if name.startswith('.') or SENSITIVE.search(name):local['excluded_sensitive_name']+=1;continue
                ext=Path(name).suffix.lower()
                if ext not in EXTENSIONS:local['excluded_extension']+=1;continue
                path=base/name
                try:info=path.lstat()
                except OSError:local['inaccessible_files']+=1;continue
                if stat.S_ISLNK(info.st_mode) or getattr(info,'st_file_attributes',0)&0x400 or not stat.S_ISREG(info.st_mode):local['excluded_links_or_special']+=1;continue
                if info.st_size>MAX_FILE:local['excluded_large']+=1;continue
                local['eligible_files']+=1;local['eligible_bytes']+=info.st_size;local_extensions[ext]+=1
        if incomplete:break
        totals.update(local);extensions.update(local_extensions);projects+=1
        if (project/'.git').is_dir() or (project/'.git').is_file():git_projects+=1
    next_index=start+projects
    return {'source':'orion-coding-directory','projects':projects,'top_level_git_projects':git_projects,
            'total_projects':len(all_projects),'project_inventory_sha256':project_hash,'start_index':start,
            'next_index':next_index if next_index<len(all_projects) else None,'timed_out':timed_out,
            'counts':dict(totals),'eligible_extensions':dict(sorted(extensions.items())),
            'coverage':'filename_size_inventory_only_no_content_indexed','content_read':False,
            'security':'name_filter_only_not_a_secret_scan'}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',type=Path,required=True)
    p.add_argument('--start',type=int,default=0);p.add_argument('--max-projects',type=int,default=25);p.add_argument('--timeout',type=int,default=180)
    args=p.parse_args()
    print(json.dumps(inventory(args.source,args.timeout,args.start,args.max_projects),sort_keys=True),flush=True)


if __name__=='__main__':main()
