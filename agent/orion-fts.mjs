// Read-only query of a separately verified Orion-produced FTS snapshot.
// This module does not import or trust arbitrary snapshots by itself.
import { lstat } from 'node:fs/promises';
import { isAbsolute, join, normalize, sep } from 'node:path';

export async function queryOrionSnapshot(path, sourceId, root, terms, limit = 8) {
  if (!Array.isArray(terms) || !terms.length || terms.length > 8 || terms.some(t => !/^[a-z0-9]{3,100}$/.test(t))) throw new Error('Invalid search terms');
  const stat = await lstat(path);
  if (!stat.isFile() || stat.isSymbolicLink() || stat.size > 2 * 1024 * 1024 * 1024) throw new Error('Unsafe snapshot');
  const { DatabaseSync } = await import('node:sqlite');
  const db = new DatabaseSync(path, { readOnly: true });
  try {
    const meta = Object.fromEntries(db.prepare('SELECT key,value FROM metadata').all().map(row => [row.key, row.value]));
    if (meta.format !== 'orion-fts-v1' || meta.source_id !== sourceId || !meta.indexed_at || !/^[a-f0-9]{64}$/.test(meta.manifest_sha256 || '')) throw new Error('Snapshot identity or metadata mismatch');
    const hasEncoding = db.prepare('PRAGMA table_info(notes)').all().some(column => column.name === 'encoding');
    const encodingColumns = hasEncoding ? 'notes.encoding, notes.replacement_count,' : "'unknown' AS encoding, NULL AS replacement_count,";
    const headerColumn = sourceId === 'chatgpt-archive' ? 'substr(notes.text,1,8192) AS source_header,' : '';
    const expression = terms.map(t => `"${t}"`).join(' OR ');
    const rows = db.prepare(`SELECT notes.rel, notes.title, notes.mtime, notes.sha256, ${encodingColumns} ${headerColumn}
      snippet(notes_fts, 1, '', '', ' … ', 40) AS snippet
      FROM notes_fts JOIN notes ON notes.rowid=notes_fts.rowid
      WHERE notes_fts MATCH ? ORDER BY bm25(notes_fts, 3.0, 1.0), notes.mtime DESC LIMIT ?`).all(expression, Math.max(1, Math.min(limit, 20)));
    const results = rows.map(row => {
      const rel = normalize(row.rel);
      if (!rel || isAbsolute(rel) || rel === '..' || rel.startsWith('..' + sep)) throw new Error('Unsafe note path in snapshot');
      let archiveMetadata;
      if (sourceId === 'chatgpt-archive') {
        const match = (row.source_header || '').match(/^Metadata: `(.+)`$/m);
        if (!match) throw new Error('Conversation snapshot metadata missing');
        archiveMetadata = JSON.parse(match[1]);
        if (!['desktop','partial','excerpt','export'].includes(archiveMetadata.coverage) || typeof archiveMetadata.title !== 'string') throw new Error('Conversation snapshot metadata invalid');
      }
      return { source_id: sourceId, path: join(root, rel), title: archiveMetadata ? archiveMetadata.title : row.title, snippet: row.snippet,
        ...(archiveMetadata ? { archive_conversation_id: archiveMetadata.conversation_id, archive_coverage: archiveMetadata.coverage } : {}),
        observed_mtime: new Date(row.mtime).toISOString(), sha256: row.sha256, encoding: row.encoding, replacement_count: row.replacement_count, evidence: 'orion_snapshot' };
    });
    return { indexed_at: meta.indexed_at, source_id: sourceId, manifest_sha256: meta.manifest_sha256,
      note_count: Number(meta.note_count), ignored_symlinks: Number(meta.ignored_symlinks),
      lossy_notes: meta.lossy_notes === undefined ? null : Number(meta.lossy_notes), results };
  } finally { db.close(); }
}
