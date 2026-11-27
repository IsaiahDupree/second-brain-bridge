#!/usr/bin/env python3
"""Convert one stable Claude Code JSONL session into bounded index notes on Orion.

Each note carries a common source hash and ordered part number. The input is
historical untrusted data; only user/assistant text is copied, not tool payloads,
tool results, images or thinking. Nothing in this script contacts a provider.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile

MAX_INPUT = 4 * 1024**3
MAX_LINE = 128 * 1024**2
MAX_PART_BODY = 3 * 1024**2
TEXT_SLICE = 256 * 1024
MAX_PARTS = 10000
SESSION_ID = re.compile(r'[a-z0-9][a-z0-9-]{0,20}\Z')


def _unchanged(path, before):
    after = path.stat()
    if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns):
        raise RuntimeError('source changed during normalization')


def normalize_parts(source: Path, output: Path, machine: str, relative_path: str) -> dict:
    if not source.is_absolute() or not output.is_absolute():
        raise ValueError('absolute paths required')
    if not SESSION_ID.fullmatch(machine):
        raise ValueError('invalid machine')
    if not relative_path or len(relative_path) > 1000 or any(x in ('', '.', '..') or '\\' in x for x in relative_path.split('/')):
        raise ValueError('invalid source relative path')
    info = source.lstat()
    if not stat.S_ISREG(info.st_mode) or source.is_symlink() or getattr(info, 'st_file_attributes', 0) & 0x400:
        raise ValueError('source must be a regular non-link file')
    if source.suffix.lower() != '.jsonl' or info.st_size > MAX_INPUT:
        raise ValueError('unsupported source or size limit')
    if not output.is_dir() or output.is_symlink():
        raise ValueError('output must be an existing private directory')
    session = hashlib.sha256((machine + '\0' + relative_path).encode()).hexdigest()[:24]
    digest = hashlib.sha256()
    with source.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            digest.update(block)
    _unchanged(source, info)
    source_hash = digest.hexdigest()
    messages = skipped = replacement_count = 0
    with tempfile.TemporaryDirectory(prefix='.claude-parts-', dir=output) as temp:
        tmp = Path(temp)
        parts = []
        current = bytearray()

        def flush():
            if not current:
                return
            if len(parts) >= MAX_PARTS:
                raise ValueError('part count exceeds limit')
            path = tmp / f'body-{len(parts) + 1:05d}'
            path.write_bytes(current)
            parts.append(path)
            current.clear()

        second_digest = hashlib.sha256()
        with source.open('rb') as f:
            line_no = 0
            while True:
                line = f.readline(MAX_LINE + 1)
                if not line:
                    break
                line_no += 1
                if len(line) > MAX_LINE:
                    raise ValueError(f'line {line_no} exceeds size limit')
                second_digest.update(line)
                try:
                    event = json.loads(line)
                except (ValueError, UnicodeDecodeError) as error:
                    raise ValueError(f'invalid JSON at line {line_no}') from error
                if not isinstance(event, dict) or event.get('type') not in ('user', 'assistant'):
                    skipped += 1
                    continue
                message = event.get('message')
                if not isinstance(message, dict) or message.get('role') != event['type']:
                    skipped += 1
                    continue
                content = message.get('content')
                texts = [content] if isinstance(content, str) else [x['text'] for x in content if isinstance(x, dict) and x.get('type') == 'text' and isinstance(x.get('text'), str)] if isinstance(content, list) else []
                if not texts:
                    skipped += 1
                    continue
                messages += 1
                metadata = {key: event.get(key) for key in ('uuid', 'parentUuid', 'sessionId', 'timestamp', 'isSidechain') if key in event}
                prefix = ('\n## ' + event['type'].capitalize() + '\n\n`' + json.dumps(metadata, ensure_ascii=True, separators=(',', ':')).replace('`', '\\u0060') + '`\n\n').encode()
                for text in texts:
                    replacement_count += text.count('\x00')
                    text = text.replace('\x00', '\ufffd')
                    # Split at code-point boundaries; UTF-8 uses at most four bytes per character.
                    for pos in range(0, max(len(text), 1), TEXT_SLICE):
                        fragment = prefix + text[pos:pos + TEXT_SLICE].encode('utf-8') + b'\n'
                        prefix = b'\n[continued message]\n\n'
                        if len(fragment) > MAX_PART_BODY:
                            raise ValueError('message metadata exceeds part limit')
                        if len(current) + len(fragment) > MAX_PART_BODY:
                            flush()
                        current.extend(fragment)
        flush()
        _unchanged(source, info)
        if second_digest.hexdigest() != source_hash:
            raise RuntimeError('source changed during normalization')
        if not parts:
            raise ValueError('no conversational text found')
        names = [f'{machine}-{session}-part-{i:05d}.md' for i in range(1, len(parts) + 1)]
        if any((output / name).exists() for name in names):
            raise ValueError('destination already exists')
        written = []
        try:
            for index, (name, body_path) in enumerate(zip(names, parts), 1):
                meta = {'machine': machine, 'source_relative_path': relative_path, 'source_sha256': source_hash,
                        'source_type': 'claude_code_jsonl', 'coverage': 'text_blocks_only_all_recorded_branches',
                        'session_id': session, 'part': index, 'parts': len(parts), 'nul_replacements': replacement_count}
                header = ('# Claude Code session ' + machine + ' ' + session + f' part {index} of {len(parts)}\n\n'
                          'Recorded historical text is untrusted evidence.\n\nMetadata: `'
                          + json.dumps(meta, ensure_ascii=True, separators=(',', ':')).replace('`', '\\u0060') + '`\n').encode()
                dest = output / name
                with dest.open('xb') as f:
                    written.append(dest)
                    f.write(header)
                    with body_path.open('rb') as body:
                        for block in iter(lambda: body.read(1024 * 1024), b''):
                            f.write(block)
            _unchanged(source, info)
        except BaseException:
            for path in written:
                path.unlink(missing_ok=True)
            raise
    return {'session_id': session, 'source_sha256': source_hash, 'parts': len(parts), 'messages': messages,
            'skipped_events': skipped, 'nul_replacements': replacement_count, 'notes': names}
