#!/usr/bin/env python3
"""Store and verify bounded, content-addressed learning receipts on Orion.

Requests contain no arbitrary paths. Receipts contain identifiers and an
excerpt hash, never the source excerpt itself. The caller provisions the
private root and verifies its Windows ACL before this helper is used.
"""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import uuid

HEX = re.compile(r'[a-f0-9]{64}\Z')
CONVERSATION = re.compile(r'[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\Z', re.I)
FIELDS = {'format','conversation_id','message_id','kind','start_offset','source','coverage','role','excerpt_sha256'}
MAX_BYTES = 16384


def validate(raw: bytes, expected: str) -> dict:
    if not isinstance(expected, str) or not HEX.fullmatch(expected) or len(raw)>MAX_BYTES or hashlib.sha256(raw).hexdigest()!=expected:
        raise ValueError('receipt hash mismatch')
    data=json.loads(raw.decode('utf8'))
    if not isinstance(data,dict) or set(data)!=FIELDS or data['format']!='chatgpt-archive-learning-reference-v1':
        raise ValueError('receipt schema mismatch')
    if not isinstance(data['conversation_id'],str) or not CONVERSATION.fullmatch(data['conversation_id']) or not isinstance(data['message_id'],str) or not data['message_id'] or len(data['message_id'])>200 or any(ord(c)<32 for c in data['message_id']):
        raise ValueError('invalid source identity')
    if data['kind'] not in ('correction','preference','decision','lesson','result') or data['source'] not in ('desktop','excerpt','export') or data['coverage'] not in ('desktop','partial','excerpt','export') or data['role'] not in ('user','assistant') or type(data['start_offset']) is not int or not 0<=data['start_offset']<=10000000 or not isinstance(data['excerpt_sha256'],str) or not HEX.fullmatch(data['excerpt_sha256']):
        raise ValueError('invalid source metadata')
    return data


def regular(path:Path) -> None:
    s=path.lstat()
    if not stat.S_ISREG(s.st_mode) or stat.S_ISLNK(s.st_mode) or getattr(s,'st_file_attributes',0)&0x400 or path.resolve(strict=True)!=path or s.st_size>MAX_BYTES:
        raise ValueError('unsafe receipt file')


def handle(root:Path, request:dict) -> dict:
    if not root.is_absolute() or root.resolve(strict=True)!=root or root.is_symlink() or not root.is_dir():
        raise ValueError('unsafe private root')
    if not isinstance(request,dict) or request.get('action') not in ('put','verify','get') or not isinstance(request.get('id'),str) or not HEX.fullmatch(request['id']):
        raise ValueError('invalid request')
    action,key=request['action'],request['id']
    if set(request)!=({'action','id','data'} if action=='put' else {'action','id'}):raise ValueError('invalid request fields')
    target=root/(key+'.json')
    if action=='put':
        if not isinstance(request['data'],str) or len(request['data'])>MAX_BYTES*2:raise ValueError('receipt data too large')
        raw=base64.b64decode(request['data'],validate=True);validate(raw,key)
        temp=root/('.staged-'+uuid.uuid4().hex)
        try:
            with temp.open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
            try:os.link(temp,target);created=True
            except FileExistsError:created=False
        finally:temp.unlink(missing_ok=True)
        regular(target);existing=target.read_bytes();validate(existing,key)
        if existing!=raw:raise ValueError('existing receipt differs')
        return {'id':key,'verified':True,'created':created,'bytes':len(raw)}
    regular(target);raw=target.read_bytes();validate(raw,key)
    result={'id':key,'verified':True,'bytes':len(raw)}
    if action=='get':result['data']=base64.b64encode(raw).decode('ascii')
    return result


def main():
    raw=sys.stdin.buffer.read(32769)
    if len(raw)>32768:raise ValueError('request too large')
    request=json.loads(raw.decode('utf8'))
    root=Path('C:/Users/Isaia/AppData/Local/SecondBrainOrion/private/learning-evidence')
    print(json.dumps(handle(root,request),separators=(',',':')))


if __name__=='__main__':
    try:main()
    except Exception as error:
        print(json.dumps({'error':type(error).__name__}),file=sys.stderr);sys.exit(1)
