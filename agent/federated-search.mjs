// Bounded retrieval from existing local indexes. No vault crawl, model call,
// index refresh, relay contact, or cloud computation is performed here.
import { createHash } from 'node:crypto';
import { execFile } from 'node:child_process';
import { existsSync } from 'node:fs';
import { lstat, open, realpath } from 'node:fs/promises';
import { homedir } from 'node:os';
import { basename, join, relative, sep } from 'node:path';
import { promisify } from 'node:util';
import { searchLearnings } from './learning-store.mjs';
import { searchArchive } from './chat-archive.mjs';

const run = promisify(execFile), home = homedir();
const STOP = new Set('a an and are as at be by can could do for from how i in is it me my of on or our please the this to use want we what when with you your'.split(' '));
const queryTerms = query => [...new Set((String(query).toLowerCase().match(/[a-z0-9]{3,}/g) || []).filter(t => !STOP.has(t)))].slice(0, 8);
const sources = [
  { id: 'agent-memory', label: 'Agent memory vault', path: join(home, '.memory', 'vault'), type: 'bridge_snapshot' },
  { id: 'research', label: 'Research vault', path: join(home, 'Documents', 'obsidian_vault', 'new_vault'), type: 'spotlight' },
];

async function snapshotSearch(source, terms, limit) {
  const root = await realpath(source.path);
  const path = join(home, 'Library', 'Application Support', 'SecondBrainBridge', createHash('sha256').update(root).digest('hex').slice(0, 20) + '.sqlite');
  if (!existsSync(path)) return { ...source, status: 'unavailable', reason: 'no_snapshot', results: [] };
  const file = await lstat(path);
  if (!file.isFile() || file.isSymbolicLink()) return { id: source.id, label: source.label, type: source.type, status: 'unavailable', reason: 'unsafe_snapshot', results: [] };
  if (file.size > 32 * 1024 * 1024) return { id: source.id, label: source.label, type: source.type, status: 'unavailable', reason: 'snapshot_exceeds_local_query_limit', results: [] };
  const { DatabaseSync } = await import('node:sqlite');
  const db = new DatabaseSync(path, { readOnly: true });
  try {
    const indexedAt = db.prepare("SELECT value FROM metadata WHERE key='indexed_at'").get()?.value || null;
    if (!indexedAt) return { ...source, status: 'unavailable', reason: 'snapshot_uninitialized', results: [] };
    if (db.prepare('SELECT count(*) AS n FROM notes').get().n > 10000) return { id: source.id, label: source.label, type: source.type, status: 'unavailable', reason: 'snapshot_exceeds_local_query_limit', results: [] };
    const clauses = terms.map(() => '(lower(title) LIKE ? OR lower(text) LIKE ?)').join(' OR ');
    const params = terms.flatMap(t => [`%${t}%`, `%${t}%`]);
    const ranking = terms.map(() => '(CASE WHEN lower(title) LIKE ? THEN 4 ELSE 0 END + CASE WHEN lower(text) LIKE ? THEN 1 ELSE 0 END)').join(' + ');
    const rows = db.prepare(`SELECT rel,title,mtime,substr(text, max(1,instr(lower(text),?)-100),500) AS snippet FROM notes WHERE ${clauses} ORDER BY (${ranking}) DESC, mtime DESC LIMIT ?`).all(terms[0], ...params, ...params, limit);
    return { id: source.id, label: source.label, type: source.type, status: 'available', indexed_at: indexedAt,
      coverage: 'dated_snapshot_not_current_vault', results: rows.map(n => ({ source_id: source.id, path: join(root, n.rel), title: n.title, snippet: n.snippet, observed_mtime: new Date(n.mtime).toISOString(), evidence: 'snapshot' })) };
  } finally { db.close(); }
}

async function spotlightSearch(source, terms, limit) {
  const root = await realpath(source.path);
  const { stdout } = await run('/usr/bin/mdfind', ['-0', '-onlyin', root, terms.join(' ')], { timeout: 5000, maxBuffer: 512 * 1024 });
  const results = [];
  for (const path of stdout.split('\0').filter(Boolean)) {
    if (results.length >= limit) break;
    if (!/\.(md|markdown|txt)$/i.test(path)) continue;
    try {
      const resolved = await realpath(path), rel = relative(root, resolved);
      if (!rel || rel.startsWith('..' + sep) || rel === '..' || (await lstat(path)).isSymbolicLink()) continue;
      const handle = await open(resolved, 'r');
      let body;
      try { const buffer = Buffer.alloc(32768); const { bytesRead } = await handle.read(buffer, 0, buffer.length, 0); body = buffer.subarray(0, bytesRead).toString('utf8'); }
      finally { await handle.close(); }
      const low = body.toLowerCase(), offset = Math.max(0, low.indexOf(terms[0]));
      const title = body.match(/^#\s+(.+)$/m)?.[1] || basename(path);
      results.push({ source_id: source.id, path: resolved, title, snippet: body.slice(Math.max(0, offset - 100), offset + 400), evidence: 'spotlight_path_live_file_prefix', prefix_only: true });
    } catch { /* Removed, inaccessible, or unsafe search hit; do not follow it. */ }
  }
  return { id: source.id, label: source.label, type: source.type, status: 'available', coverage: 'spotlight_coverage_and_freshness_unknown', results };
}

export async function searchSecondBrain(query, limit = 8, { learningRoot } = {}) {
  const terms = queryTerms(query), count = Math.max(1, Math.min(Number(limit) || 8, 20));
  if (!terms.length) return { query, generated_at: new Date().toISOString(), sources: [], warning: 'No searchable terms.' };
  const resolved = await Promise.all(sources.map(async source => {
    try { return await (source.type === 'spotlight' ? spotlightSearch(source, terms, count) : snapshotSearch(source, terms, count)); }
    catch (error) { return { id: source.id, label: source.label, type: source.type, status: 'unavailable', reason: error.code || 'search_failed', results: [] }; }
  }));
  try { resolved.push(await searchArchive(terms.join(' '), count)); }
  catch { resolved.push({ id: 'chatgpt-archive', label: 'ChatGPT archive', type: 'private_local_fts', status: 'unavailable', reason: 'archive_unavailable', results: [] }); }
  try {
    const candidates = await searchLearnings(terms.join(' '), learningRoot, count);
    resolved.push({ id: 'learning-candidates', label: 'Shared learning candidates', type: 'bounded_local_records', status: 'available', coverage: 'candidate_records_only', results: candidates.map(c => ({ source_id: 'learning-candidates', candidate_id: c.id, path: c.path, title: c.title, snippet: c.lesson, evidence: 'unverified_candidate', recorded_at: c.recorded_at, project: c.project })) });
  } catch (error) { resolved.push({ id: 'learning-candidates', label: 'Shared learning candidates', status: 'unavailable', reason: error.code || 'search_failed', results: [] }); }
  return { query, generated_at: new Date().toISOString(), sources: resolved, warning: 'Search is incomplete by design; verify sources and freshness before relying on a result.' };
}

export async function getKnowledgeNote(sourceId, path) {
  const source = sources.find(item => item.id === sourceId);
  if (!source || typeof path !== 'string' || !/\.(md|markdown|txt)$/i.test(path)) throw new Error('Invalid source or note');
  const root = await realpath(source.path), resolved = await realpath(path), rel = relative(root, resolved);
  if (!rel || rel === '..' || rel.startsWith('..' + sep) || (await lstat(path)).isSymbolicLink()) throw new Error('Note is outside the selected vault or is a symlink');
  const handle = await open(resolved, 'r');
  try {
    const stat = await handle.stat();
    if (!stat.isFile()) throw new Error('Note must be a regular file');
    const buffer = Buffer.alloc(65536), { bytesRead } = await handle.read(buffer, 0, buffer.length, 0);
    return { source_id: sourceId, path: resolved, body: buffer.subarray(0, bytesRead).toString('utf8'),
      modified_at: stat.mtime.toISOString(), truncated: stat.size > bytesRead, observed_at: new Date().toISOString(), evidence: 'live_file' };
  } finally { await handle.close(); }
}
