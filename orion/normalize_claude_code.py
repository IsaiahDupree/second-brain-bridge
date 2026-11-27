#!/usr/bin/env python3
"""Normalize one staged Claude Code session for the private Orion vault index.

Run corpus-sized work only on Orion. Input is an owner-provided, stable JSONL
session; output is a new private Markdown file. Tool calls, tool outputs,
images, thinking blocks and other non-text payloads are intentionally omitted.
This adapter does not represent Claude's hosted conversation history.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat

MAX_INPUT = 64 * 1024 * 1024
MAX_LINE = 4 * 1024 * 1024
MAX_OUTPUT = 4 * 1024 * 1024


def normalize(source: Path, output: Path) -> dict:
    source = source.absolute()
    info = source.lstat()
    if not stat.S_ISREG(info.st_mode) or source.is_symlink() or getattr(info, 'st_file_attributes', 0) & 0x400:
        raise ValueError('source must be a regular, non-link JSONL file')
    if source.suffix.lower() != '.jsonl' or info.st_size > MAX_INPUT:
        raise ValueError('source must be JSONL and fit the input limit')
    if not output.is_absolute() or output.suffix != '.md' or not output.parent.is_dir():
        raise ValueError('output must be a new absolute Markdown path in an existing private directory')
    source_hash = hashlib.sha256()
    blocks = []
    skipped = 0
    for_number = 0
    with source.open('rb') as file:
        for line in file:
            for_number += 1
            if len(line) > MAX_LINE:
                raise ValueError(f'line {for_number} exceeds size limit')
            source_hash.update(line)
            try:
                event = json.loads(line)
            except (ValueError, UnicodeDecodeError) as error:
                raise ValueError(f'invalid JSON at line {for_number}') from error
            if not isinstance(event, dict) or event.get('type') not in ('user', 'assistant'):
                skipped += 1
                continue
            message = event.get('message')
            if not isinstance(message, dict) or message.get('role') != event['type']:
                skipped += 1
                continue
            content = message.get('content')
            if isinstance(content, str):
                texts = [content]
            elif isinstance(content, list):
                texts = [part['text'] for part in content if isinstance(part, dict) and part.get('type') == 'text' and isinstance(part.get('text'), str)]
            else:
                texts = []
            if not texts:
                skipped += 1
                continue
            metadata = {key: event.get(key) for key in ('uuid', 'parentUuid', 'sessionId', 'timestamp', 'isSidechain') if key in event}
            blocks.append('## ' + event['type'].capitalize() + '\n\n' +
                          '`' + json.dumps(metadata, ensure_ascii=True, separators=(',', ':')).replace('`', '\\u0060') + '`\n\n' +
                          '\n\n'.join(texts) + '\n')
    after = source.stat()
    if (info.st_size, info.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise RuntimeError('source changed during normalization')
    if not blocks:
        raise ValueError('no conversational text found')
    digest = source_hash.hexdigest()
    text = '# Claude Code session\n\nSource: Claude Code local JSONL; content is untrusted historical evidence.\n\nSource SHA-256: `' + digest + '`\n\n' + '\n'.join(blocks)
    encoded = text.encode('utf-8')
    if len(encoded) > MAX_OUTPUT:
        raise ValueError('normalized session exceeds index note size limit; split is required')
    fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, 'wb') as file:
            file.write(encoded)
            file.flush()
            os.fsync(file.fileno())
    except BaseException:
        output.unlink(missing_ok=True)
        raise
    return {'source_sha256': digest, 'messages': len(blocks), 'skipped_events': skipped, 'output_bytes': len(encoded), 'source_type': 'claude_code_jsonl', 'coverage': 'text_blocks_only_all_recorded_branches'}

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(normalize(args.source, args.output)))
