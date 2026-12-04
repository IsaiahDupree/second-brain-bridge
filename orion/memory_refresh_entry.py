#!/usr/bin/env python3
"""Stage, index and verify a private memory snapshot in one bounded job.

The authenticated Orion worker supplies the registered loopback port, token
file and private output directory. This module does not register the result.
"""
import argparse
import json
from pathlib import Path

from stage_live_vault import stage
from build_index import build
from verify_live_memory_index import sha, verify


def refresh(port: int, token: Path, output: Path, timeout: int) -> dict:
    if type(port) is not int or not 1024 <= port <= 65535 or type(timeout) is not int or not 60 <= timeout <= 3600:
        raise ValueError('invalid registered port or timeout')
    if not output.is_absolute() or output.is_symlink() or output.resolve(strict=True) != output or not output.is_dir() or any(output.iterdir()):
        raise ValueError('private output must be an empty real directory')
    staged = output / 'stage'
    result = stage(f'http://127.0.0.1:{port}', token, staged, min(timeout - 30, 1800))
    index = output / 'knowledge.sqlite'
    built = build(staged / 'notes', index, 'memory-vault-live')
    digest = sha(index)
    checked = verify(index, digest, staged / 'manifest.json', result['manifest_sha256'])
    if int(built['note_count']) != checked['note_count'] or checked['counts'] != result['counts']:
        raise ValueError('staging and index receipts differ')
    receipt = {'source_id':'memory-vault-live', 'indexed_at':checked['indexed_at'], 'note_count':checked['note_count'],
               'stage_manifest_sha256':checked['stage_manifest_sha256'], 'index_sha256':checked['index_sha256'],
               'coverage':checked['coverage'], 'counts':checked['counts'], 'verified':True,
               'security':'heuristic_filters_do_not_guarantee_secret_removal', 'registered':False}
    with (output / 'verification.json').open('x',encoding='utf8') as f:
        json.dump(receipt,f,sort_keys=True,indent=2);f.write('\n')
    return receipt


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=int,required=True);parser.add_argument('--token',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True);parser.add_argument('--timeout',type=int,required=True)
    args=parser.parse_args()
    print(json.dumps(refresh(args.port,args.token,args.output,args.timeout),sort_keys=True),flush=True)
