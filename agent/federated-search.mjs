// Bounded retrieval from existing local indexes. No vault crawl, model call,
// index refresh, relay contact, or cloud computation is performed here.
import { createHash } from 'node:crypto';
import { execFile } from 'node:child_process';
import { existsSync } from 'node:fs';
import { lstat, open, realpath, readFile } from 'node:fs/promises';
import { homedir } from 'node:os';
import { basename, join, relative, sep } from 'node:path';
import { promisify } from 'node:util';
import { searchLearnings } from './learning-store.mjs';
import { searchArchive } from './chat-archive.mjs';
import { queryOrionSnapshot, readClaudeCodeSnapshot } from './orion-fts.mjs';

const run = promisify(execFile), home = homedir();
const STOP = new Set('a an and are as at be by can could do for from how i in is it me my of on or our please the this to use want we what when with you your'.split(' '));
const queryTerms = query => [...new Set((String(query).toLowerCase().match(/[a-z0-9]{3,}/g) || []).filter(t => !STOP.has(t)))].slice(0, 8);
const sources = [
  { id: 'agent-memory', label: 'Agent memory vault', path: join(home, '.memory', 'vault'), type: 'bridge_snapshot' },
  { id: 'research', label: 'Research vault', path: join(home, 'Documents', 'obsidian_vault', 'new_vault'), type: 'spotlight' },
];
const bookRoot = join(home, 'Documents', 'Software');
const bookDirectories = ['Trading Knowledge/books', 'Trading Knowledge/strategies', 'Bug-Bounty-Knowledge/books', 'Bug-Bounty-Knowledge/techniques'];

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

async function verifiedOrionSnapshot(sourceId) {
  if (!['research', 'chatgpt-archive', 'book-knowledge', 'claude-code-orion', 'claude-code-mac'].includes(sourceId)) throw new Error('invalid_snapshot_source');
  const dir = join(home, 'Library', 'Application Support', 'SecondBrainBridge', 'orion-snapshots');
  const info = await lstat(dir);
  if (!info.isDirectory() || info.isSymbolicLink() || info.uid !== process.getuid() || (info.mode & 0o077)) throw new Error('unsafe_snapshot_directory');
  const manifestPath = join(dir, `${sourceId}-current.json`);
  const manifestInfo = await lstat(manifestPath);
  if (!manifestInfo.isFile() || manifestInfo.isSymbolicLink() || manifestInfo.uid !== process.getuid() || (manifestInfo.mode & 0o077) || manifestInfo.size > 8192) throw new Error('unsafe_snapshot_manifest');
  const manifest = JSON.parse(await readFile(manifestPath, 'utf8'));
  if (manifest.source_id !== sourceId || !/^[a-f0-9]{64}$/.test(manifest.sha256 || '') || manifest.file !== `${sourceId}-${manifest.sha256}.sqlite`) throw new Error('snapshot_manifest_invalid');
  const path = join(dir, manifest.file), snapshotInfo = await lstat(path);
  if (!snapshotInfo.isFile() || snapshotInfo.isSymbolicLink() || snapshotInfo.uid !== process.getuid() || (snapshotInfo.mode & 0o077) || snapshotInfo.size > 8 * 1024 * 1024) throw new Error('unsafe_snapshot_file');
  const digest = createHash('sha256').update(await readFile(path)).digest('hex');
  if (digest !== manifest.sha256) throw new Error('snapshot_hash_mismatch');
  return {path,manifest,dir};
}

async function orionSnapshotSearch(sourceId, terms, limit) {
  const {path,manifest,dir} = await verifiedOrionSnapshot(sourceId);
  const labels = { research: 'Research vault', 'chatgpt-archive': 'ChatGPT archive', 'book-knowledge': 'Book and technique notes', 'claude-code-orion': 'Orion Claude Code sessions', 'claude-code-mac': 'Mac Claude Code sessions' };
  const base = { id: `orion-${sourceId}`, label: `${labels[sourceId]} · Orion snapshot`, type: 'orion_fts_snapshot' };
  const root = sourceId === 'research' ? await realpath(sources.find(source => source.id === 'research').path) : sourceId === 'book-knowledge' ? await realpath(bookRoot) : dir;
  const found = await queryOrionSnapshot(path, sourceId, root, terms, limit);
  if (found.note_count !== manifest.note_count || found.lossy_notes !== manifest.lossy_notes) throw new Error('snapshot_coverage_mismatch');
  const results = found.results.map(result => {
    if (sourceId === 'research' || sourceId === 'book-knowledge') return { ...result, snapshot_source_id: base.id };
    if (sourceId === 'claude-code-orion' || sourceId === 'claude-code-mac') {
      const id = basename(result.path).replace(/\.md$/i, '');
      if (sourceId === 'claude-code-orion' ? !/^orion-[a-f0-9]{24}$/.test(id) : id !== `mac-${result.original_session_id}-part-${String(result.session_part).padStart(5,'0')}`) throw new Error('invalid_session_id');
      const {path: ignoredPath, ...rest} = result;
      return {...rest, session_id:id, snapshot_source_id:base.id};
    }
    const filename = basename(result.path), id = filename.replace(/\.md$/i, '');
    if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(id) || result.archive_conversation_id !== id) throw new Error('invalid_conversation_id');
    const { path: ignoredPath, ...rest } = result;
    return { ...rest, source_id: 'chatgpt-archive', snapshot_source_id: base.id, conversation_id: id, coverage: result.archive_coverage, url: `https://chatgpt.com/c/${id}` };
  });
  const coverage = { research: 'dated_staged_markdown_and_text_snapshot', 'chatgpt-archive': 'partial_archive_all_recorded_visible_branches', 'book-knowledge': 'selected_book_summaries_and_technique_notes_not_full_books', 'claude-code-orion': 'orion_local_claude_code_text_only_not_hosted_chats', 'claude-code-mac': 'mac_regular_sessions_only_linked_sessions_and_hosted_chats_excluded' };
  return { ...base, status: 'available', coverage: coverage[sourceId], indexed_at: found.indexed_at,
    job_id: /^wrk_[a-f0-9]{32}$/.test(manifest.job_id || '') ? manifest.job_id : null, transport: manifest.transport === 'authenticated_orion_worker' ? 'authenticated_orion_worker' : 'manual_orion_transfer',
    note_count: found.note_count, lossy_notes: found.lossy_notes, ...(sourceId === 'claude-code-mac' && manifest.session_counts ? {session_counts:manifest.session_counts} : {}), manifest_sha256: found.manifest_sha256, results };
}

export async function searchSecondBrain(query, limit = 8, { learningRoot } = {}) {
  const terms = queryTerms(query), count = Math.max(1, Math.min(Number(limit) || 8, 20));
  if (!terms.length) return { query, generated_at: new Date().toISOString(), sources: [], warning: 'No searchable terms.' };
  const resolved = await Promise.all(sources.map(async source => {
    try { return await (source.type === 'spotlight' ? spotlightSearch(source, terms, count) : snapshotSearch(source, terms, count)); }
    catch (error) { return { id: source.id, label: source.label, type: source.type, status: 'unavailable', reason: error.code || 'search_failed', results: [] }; }
  }));
  try { resolved.push(await orionSnapshotSearch('research', terms, count)); }
  catch (error) { resolved.push({ id: 'orion-research', label: 'Research vault · Orion snapshot', type: 'orion_fts_snapshot', status: 'unavailable', reason: error.code || error.message || 'search_failed', results: [] }); }
  try { resolved.push(await orionSnapshotSearch('chatgpt-archive', terms, count)); }
  catch (error) { resolved.push({ id: 'orion-chatgpt-archive', label: 'ChatGPT archive · Orion snapshot', type: 'orion_fts_snapshot', status: 'unavailable', reason: error.code || error.message || 'search_failed', results: [] }); }
  try { resolved.push(await orionSnapshotSearch('book-knowledge', terms, count)); }
  catch (error) { resolved.push({ id: 'orion-book-knowledge', label: 'Book and technique notes · Orion snapshot', type: 'orion_fts_snapshot', status: 'unavailable', reason: error.code || error.message || 'search_failed', results: [] }); }
  try { resolved.push(await orionSnapshotSearch('claude-code-orion', terms, count)); }
  catch (error) { resolved.push({ id: 'orion-claude-code-orion', label: 'Orion Claude Code sessions · Orion snapshot', type: 'orion_fts_snapshot', status: 'unavailable', reason: error.code || error.message || 'search_failed', results: [] }); }
  try { resolved.push(await orionSnapshotSearch('claude-code-mac', terms, count)); }
  catch (error) { resolved.push({ id: 'orion-claude-code-mac', label: 'Mac Claude Code sessions · Orion snapshot', type: 'orion_fts_snapshot', status: 'unavailable', reason: error.code || error.message || 'search_failed', results: [] }); }
  try {
    const archive = await searchArchive(terms.join(' '), count);
    resolved.push(archive);
    const snapshot = resolved.find(source => source.id === 'orion-chatgpt-archive');
    if (snapshot?.status === 'available') snapshot.current_archive_coverage = { conversations: archive.conversations, coverage: archive.coverage, searchable_messages: archive.searchable_messages, observed_at: archive.observed_at, note: 'Current archive inventory; the Orion snapshot is separately dated.' };
  }
  catch { resolved.push({ id: 'chatgpt-archive', label: 'ChatGPT archive', type: 'private_local_fts', status: 'unavailable', reason: 'archive_unavailable', results: [] }); }
  try {
    const candidates = await searchLearnings(terms.join(' '), learningRoot, count);
    resolved.push({ id: 'learning-candidates', label: 'Shared learning candidates', type: 'bounded_local_records', status: 'available', coverage: 'candidate_records_only', results: candidates.map(c => ({ source_id: 'learning-candidates', candidate_id: c.id, path: c.path, title: c.title, snippet: c.lesson, evidence: 'unverified_candidate', recorded_at: c.recorded_at, project: c.project })) });
  } catch (error) { resolved.push({ id: 'learning-candidates', label: 'Shared learning candidates', status: 'unavailable', reason: error.code || 'search_failed', results: [] }); }
  return { query, generated_at: new Date().toISOString(), sources: resolved, warning: 'Search is incomplete by design; verify sources and freshness before relying on a result.' };
}

export async function getClaudeCodeSession(id, offset = 0, limit = 10000) {
  const sourceId = /^mac-/.test(id) ? 'claude-code-mac' : 'claude-code-orion';
  const {path,manifest} = await verifiedOrionSnapshot(sourceId);
  const result = await readClaudeCodeSnapshot(path,id,offset,limit,sourceId);
  return {...result, job_id:manifest.job_id, snapshot_artifact_sha256:manifest.sha256, coverage:sourceId === 'claude-code-mac' ? 'mac_regular_sessions_only_linked_sessions_and_hosted_chats_excluded' : 'orion_local_claude_code_text_only_not_hosted_chats'};
}

export async function getKnowledgeNote(sourceId, path) {
  const source = sources.find(item => item.id === sourceId);
  if ((!source && sourceId !== 'book-knowledge') || typeof path !== 'string' || !/\.(md|markdown|txt)$/i.test(path)) throw new Error('Invalid source or note');
  const roots = source ? [await realpath(source.path)] : (await Promise.allSettled(bookDirectories.map(dir => realpath(join(bookRoot, dir))))).filter(r => r.status === 'fulfilled').map(r => r.value);
  const resolved = await realpath(path);
  const within = roots.some(root => { const rel = relative(root, resolved); return rel && rel !== '..' && !rel.startsWith('..' + sep); });
  if (!within || (await lstat(path)).isSymbolicLink()) throw new Error('Note is outside the selected vault or is a symlink');
  const handle = await open(resolved, 'r');
  try {
    const stat = await handle.stat();
    if (!stat.isFile()) throw new Error('Note must be a regular file');
    const buffer = Buffer.alloc(65536), { bytesRead } = await handle.read(buffer, 0, buffer.length, 0);
    return { source_id: sourceId, path: resolved, body: buffer.subarray(0, bytesRead).toString('utf8'),
      modified_at: stat.mtime.toISOString(), truncated: stat.size > bytesRead, observed_at: new Date().toISOString(), evidence: 'live_file' };
  } finally { await handle.close(); }
}
