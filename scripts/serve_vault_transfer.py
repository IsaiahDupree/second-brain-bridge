#!/usr/bin/env python3
"""Task-scoped loopback-only, read-only source for Orion vault staging.

This process serves bounded directory listings and individual text files; it
does not index, transform, or write vault data. The caller must stop it and
its SSH tunnel after the authenticated transfer has finished.
"""
import argparse
from collections import OrderedDict
import hmac
import json
import os
from pathlib import Path
import re
import stat
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit

MAX_FILE=4*1024*1024
MAX_ENTRIES=10000
EXTENSIONS={'.md','.markdown','.txt'}
TOKEN=re.compile(r'[a-f0-9]{64}\Z')


def token_file(path: Path) -> str:
    st=path.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_size!=64:
        raise ValueError('unsafe token file')
    value=path.read_text('ascii')
    if not TOKEN.fullmatch(value):raise ValueError('invalid token')
    return value


def components(value: str) -> list:
    if not isinstance(value,str) or len(value)>4096 or '\x00' in value or '\\' in value or value.startswith('/'):
        raise ValueError('invalid path')
    parts=value.split('/') if value else []
    if any(not p or p in ('.','..') or p.startswith('.') for p in parts):raise ValueError('invalid path')
    return parts


class Vault:
    def __init__(self, root: Path):
        if not root.is_absolute() or root.is_symlink() or root.resolve(strict=True)!=root or not root.is_dir():
            raise ValueError('root must be an absolute real directory')
        if not hasattr(os,'O_NOFOLLOW') or not hasattr(os,'O_DIRECTORY'):raise RuntimeError('no-follow opens required')
        self.root_fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        self.list_cache=OrderedDict()

    def close(self):os.close(self.root_fd)

    def open_path(self, parts, directory):
        fd=os.dup(self.root_fd)
        try:
            for i,part in enumerate(parts):
                flags=os.O_RDONLY|os.O_NOFOLLOW
                if i<len(parts)-1 or directory:flags|=os.O_DIRECTORY
                child=os.open(part,flags,dir_fd=fd)
                os.close(fd);fd=child
            return fd
        except BaseException:
            os.close(fd)
            raise

    def list(self, path, offset, limit):
        if type(offset) is not int or not 0<=offset<=MAX_ENTRIES or type(limit) is not int or not 1<=limit<=200:
            raise ValueError('invalid pagination')
        fd=self.open_path(components(path),True)
        try:
            before=os.fstat(fd);identity=(before.st_dev,before.st_ino,before.st_mtime_ns)
            cached=self.list_cache.get(path)
            if cached and cached[0]==identity:
                items=cached[1];self.list_cache.move_to_end(path)
            else:
                names=os.listdir(fd)
                if len(names)>MAX_ENTRIES:raise ValueError('directory exceeds limit')
                names.sort();items=[]
                for name in names:
                    if name.startswith('.') or '/' in name or '\\' in name:continue
                    try:s=os.stat(name,dir_fd=fd,follow_symlinks=False)
                    except FileNotFoundError:raise ValueError('directory changed')
                    kind='directory' if stat.S_ISDIR(s.st_mode) else 'file' if stat.S_ISREG(s.st_mode) and Path(name).suffix.lower() in EXTENSIONS else None
                    if kind:items.append({'name':name,'kind':kind,'size':s.st_size,'mtime_ns':s.st_mtime_ns})
                self.list_cache[path]=(identity,items)
                while len(self.list_cache)>2:self.list_cache.popitem(last=False)
            after=os.fstat(fd)
            if (before.st_dev,before.st_ino,before.st_mtime_ns)!=(after.st_dev,after.st_ino,after.st_mtime_ns):raise ValueError('directory changed')
            return {'entries':items[offset:offset+limit],'next_offset':offset+limit if offset+limit<len(items) else None,'total':len(items),'directory_mtime_ns':before.st_mtime_ns}
        finally:os.close(fd)

    def read(self, path):
        parts=components(path)
        if not parts or Path(parts[-1]).suffix.lower() not in EXTENSIONS:raise ValueError('unsupported file')
        fd=self.open_path(parts,False)
        try:
            before=os.fstat(fd)
            if not stat.S_ISREG(before.st_mode) or before.st_size>MAX_FILE:raise ValueError('unsupported file')
            with os.fdopen(os.dup(fd),'rb') as f:data=f.read(MAX_FILE+1)
            after=os.fstat(fd)
            identity=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns)
            if identity(before)!=identity(after) or len(data)!=before.st_size:raise ValueError('file changed')
            return data,{'size':before.st_size,'mtime_ns':before.st_mtime_ns}
        finally:os.close(fd)


def handler(vault, token):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):
            if not hmac.compare_digest(self.headers.get('Authorization',''), 'Bearer '+token):
                self.send_error(403);return
            try:
                parsed=urlsplit(self.path);query=parse_qs(parsed.query,keep_blank_values=True,strict_parsing=True)
                if parsed.path=='/list' and set(query)=={'path','offset','limit'} and all(len(v)==1 for v in query.values()):
                    data=json.dumps(vault.list(query['path'][0],int(query['offset'][0]),int(query['limit'][0])),ensure_ascii=True).encode();meta=None
                elif parsed.path=='/read' and set(query)=={'path'} and len(query['path'])==1:
                    data,meta=vault.read(query['path'][0])
                else:raise ValueError('invalid request')
                self.send_response(200);self.send_header('Content-Type','application/octet-stream' if meta else 'application/json');self.send_header('Content-Length',str(len(data)))
                self.send_header('Cache-Control','no-store')
                if meta:self.send_header('X-Source-Size',str(meta['size']));self.send_header('X-Source-Mtime-Ns',str(meta['mtime_ns']))
                self.end_headers();self.wfile.write(data)
            except (ValueError,OSError,UnicodeError):self.send_error(400)
    return Handler


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True);p.add_argument('--token-file',type=Path,required=True);p.add_argument('--port',type=int,required=True)
    a=p.parse_args()
    if not 1024<=a.port<=65535:raise ValueError('invalid port')
    v=Vault(a.root)
    try:
        with HTTPServer(('127.0.0.1',a.port),handler(v,token_file(a.token_file))) as server:server.serve_forever(poll_interval=0.5)
    finally:v.close()
