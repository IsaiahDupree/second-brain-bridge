"""Entry point for the pinned Orion Claude Code index builder bundle."""
import argparse
import json
from pathlib import Path

from build_index import build
from normalize_claude_code_corpus import run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--source-id', required=True, choices=['claude-code-mac'])
    args = parser.parse_args()
    if args.output.name != 'knowledge.sqlite' or args.output.exists():
        raise ValueError('expected a new knowledge.sqlite worker output')
    job_dir = args.output.parent.parent
    normalized = job_dir / 'claude-normalized'
    report = job_dir / 'claude-normalization-report.json'
    summary = run(args.source, normalized, 'mac', report, chunked=True)
    index = build(normalized, args.output, args.source_id)
    coverage = {'source_id': args.source_id, 'counts': summary['counts'],
                'coverage': summary['coverage'], 'indexed_parts': int(index['note_count']),
                'untrusted_historical_text': True, 'hosted_claude_chats': False}
    with (args.output.parent / 'claude-coverage.json').open('x', encoding='utf-8') as f:
        json.dump(coverage, f)
    print(json.dumps({'source_id': args.source_id, 'counts': summary['counts'],
                      'manifest_sha256': index['manifest_sha256']}))


if __name__ == '__main__':
    main()
