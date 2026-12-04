// Bounded retrieval from existing local indexes. No vault crawl, model call,
// index refresh, relay contact, or cloud computation is performed here.
import { createHash } from 'node:crypto';
import { execFile } from 'node:child_process';
import { lstat, open, realpath, readFile } from 'node:fs/promises';
import { homedir } from 'node:os';
import { basename, join, relative, sep } from 'node:path';
import { promisify } from 'node:util';
import { searchSharedLearnings, listSharedLearnings } from './learning-access.mjs';
import { searchArchive, searchArchiveLearnings } from './chat-archive.mjs';
import { queryOrionSnapshot, readClaudeCodeSnapshot, readEngineeringPdfPage } from './orion-fts.mjs';
import { searchMemorySnapshot } from './memory-snapshot.mjs';
import { searchOrionGraph } from './orion-remote-search.mjs';
import { searchOrionRepositories } from './orion-repository-search.mjs';
import { searchOrionMemory } from './orion-memory-search.mjs';
import { searchOrionEngineeringBooks,readOrionEngineeringBook,ownsOrionEngineeringBookPage } from './orion-engineering-books.mjs';

const run = promisify(execFile), home = homedir();
const STOP = new Set('a an and are as at be by can could do for from how i in is it me my of on or our please the this to use want we what when with you your'.split(' '));
const queryTerms = query => [...new Set((String(query).toLowerCase().match(/[a-z0-9]{3,}/g) || []).filter(t => !STOP.has(t)))].slice(0, 8);
const sources = [
  { id: 'agent-memory', label: 'Agent memory vault', path: join(home, '.memory', 'vault'), type: 'bridge_snapshot' },
  { id: 'research', label: 'Research vault', path: join(home, 'Documents', 'obsidian_vault', 'new_vault'), type: 'spotlight' },
];
const bookRoot = join(home, 'Documents', 'Software');
const bookDirectories = ['Trading Knowledge/books', 'Trading Knowledge/strategies', 'Bug-Bounty-Knowledge/books', 'Bug-Bounty-Knowledge/techniques'];

async function spotlightSearch(source, terms, limit) {
  const root = await realpath(source.path);
  // Spotlight's content result order is not a title ranking. Retrieve filename
  // matches separately so a directly named note is not buried by incidental
  // mentions in other files. Terms are already constrained to ASCII tokens.
  const nameQuery=terms.map(t=>`kMDItemFSName == "*${t}*"cd`).join(' && ');
  const attempts=await Promise.allSettled([
    run('/usr/bin/mdfind',['-0','-onlyin',root,nameQuery],{timeout:5000,maxBuffer:512*1024}),
    run('/usr/bin/mdfind',['-0','-onlyin',root,terms.join(' ')],{timeout:5000,maxBuffer:512*1024}),
  ]);
  if(attempts.every(x=>x.status==='rejected'))throw Error('Spotlight unavailable');
  const paths=x=>x.status==='fulfilled'?x.value.stdout.split('\0').filter(Boolean).filter(p=>/\.(md|markdown|txt)$/i.test(p)).slice(0,1000):[];
  const normalized=p=>basename(p).replace(/\.(md|markdown|txt)$/i,'').toLowerCase().replace(/[^a-z0-9]+/g,' ').trim();
  const wanted=terms.join(' '),names=paths(attempts[0]).sort((a,b)=>Number(normalized(b)===wanted)-Number(normalized(a)===wanted)||a.localeCompare(b));
  const candidates=[...new Set([...names,...paths(attempts[1])])];
  const results = [];
  for (const path of candidates) {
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
  return { id: source.id, label: source.label, type: source.type, status: attempts.some(x=>x.status==='rejected')?'partial':'available', coverage: 'spotlight_coverage_and_freshness_unknown', results };
}

async function verifiedOrionSnapshot(sourceId) {
  if (!['research', 'chatgpt-archive', 'book-knowledge', 'claude-code-orion', 'claude-code-mac', 'engineering-pdf-pages'].includes(sourceId)) throw new Error('invalid_snapshot_source');
  const dir = join(home, 'Library', 'Application Support', 'SecondBrainBridge', 'orion-snapshots');
  const info = await lstat(dir);
  if (!info.isDirectory() || info.isSymbolicLink() || info.uid !== process.getuid() || (info.mode & 0o077)) throw new Error('unsafe_snapshot_directory');
  const manifestPath = join(dir, `${sourceId}-current.json`);
  const manifestInfo = await lstat(manifestPath);
  if (!manifestInfo.isFile() || manifestInfo.isSymbolicLink() || manifestInfo.uid !== process.getuid() || (manifestInfo.mode & 0o077) || manifestInfo.size > 8192) throw new Error('unsafe_snapshot_manifest');
  const manifest = JSON.parse(await readFile(manifestPath, 'utf8'));
  if (manifest.source_id !== sourceId || !/^[a-f0-9]{64}$/.test(manifest.sha256 || '') || manifest.file !== `${sourceId}-${manifest.sha256}.sqlite`) throw new Error('snapshot_manifest_invalid');
  const path = join(dir, manifest.file), snapshotInfo = await lstat(path);
  if (!snapshotInfo.isFile() || snapshotInfo.isSymbolicLink() || snapshotInfo.uid !== process.getuid() || (snapshotInfo.mode & 0o077) || snapshotInfo.size > 64 * 1024 * 1024) throw new Error('unsafe_snapshot_file');
  const digest = createHash('sha256').update(await readFile(path)).digest('hex');
  if (digest !== manifest.sha256) throw new Error('snapshot_hash_mismatch');
  return {path,manifest,dir};
}

async function orionSnapshotSearch(sourceId, terms, limit) {
  const {path,manifest,dir} = await verifiedOrionSnapshot(sourceId);
  const labels = { research: 'Research vault', 'chatgpt-archive': 'ChatGPT archive', 'book-knowledge': 'Book and technique notes', 'claude-code-orion': 'Orion Claude Code sessions', 'claude-code-mac': 'Mac Claude Code sessions', 'engineering-pdf-pages':'Engineering PDF pages' };
  const base = { id: `orion-${sourceId}`, label: `${labels[sourceId]} · Orion snapshot`, type: 'orion_fts_snapshot' };
  const root = sourceId === 'research' ? await realpath(sources.find(source => source.id === 'research').path) : sourceId === 'book-knowledge' ? await realpath(bookRoot) : dir;
  const found = await queryOrionSnapshot(path, sourceId, root, terms, limit);
  if (found.note_count !== manifest.note_count || found.lossy_notes !== manifest.lossy_notes) throw new Error('snapshot_coverage_mismatch');
  const results = found.results.map(result => {
    if (sourceId === 'research' || sourceId === 'book-knowledge') return { ...result, snapshot_source_id: base.id };
    if (sourceId === 'engineering-pdf-pages') {
      const id=basename(result.path).replace(/\.md$/i,'');
      if(id!==result.pdf_sha256+'-p'+String(result.pdf_page).padStart(4,'0'))throw new Error('invalid_pdf_page_id');
      const {path:ignoredPath,...rest}=result;
      return {...rest,page_id:id,snapshot_source_id:base.id};
    }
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
  const coverage = { research: 'dated_staged_markdown_and_text_snapshot', 'chatgpt-archive': 'partial_archive_all_recorded_visible_branches', 'book-knowledge': 'selected_book_summaries_and_technique_notes_not_full_books', 'claude-code-orion': 'orion_local_claude_code_text_only_not_hosted_chats', 'claude-code-mac': 'mac_staged_sessions_only_not_hosted_chats', 'engineering-pdf-pages':'selected_pdf_pages_text_only_no_ocr' };
  return { ...base, status: 'available', coverage: coverage[sourceId], indexed_at: found.indexed_at,
    job_id: /^(?:wrk|job)_[a-f0-9]{32}$/.test(manifest.job_id || '') ? manifest.job_id : null, transport: ['authenticated_orion_worker','authenticated_orion_sftp'].includes(manifest.transport) ? manifest.transport : 'manual_orion_transfer',
    note_count: found.note_count, lossy_notes: found.lossy_notes, ...(sourceId === 'claude-code-mac' && manifest.session_counts ? {session_counts:manifest.session_counts} : {}), manifest_sha256: found.manifest_sha256, results };
}

const SOURCE_IDS = ['agent-memory','research','orion-research','orion-chatgpt-archive','orion-book-knowledge',
  'orion-claude-code-orion','orion-claude-code-mac','orion-engineering-pdf-pages','orion-engineering-book-pages','orion-graph',
  'orion-repositories','orion-memory-vault','chatgpt-archive','chatgpt-archive-learnings','learning-candidates'];

export async function searchSecondBrain(query, limit = 8, { learningRoot, repositoryScope = 'other', sourceIds } = {}) {
  if (!['other','environment','all'].includes(repositoryScope)) throw new Error('Invalid repository search scope');
  if (sourceIds !== undefined && (!Array.isArray(sourceIds) || !sourceIds.length || sourceIds.length > 20 || sourceIds.some(id => typeof id !== 'string' || !/^[a-z0-9-]{1,80}$/.test(id)))) throw new Error('Invalid source IDs');
  const wanted = sourceIds ? new Set(sourceIds) : null, should = id => !wanted || wanted.has(id);
  const responseScope = wanted ? {requested_source_ids:[...wanted], omitted_source_count:SOURCE_IDS.filter(id=>!wanted.has(id)).length,
    unreturned_source_ids:[...wanted].filter(id=>!SOURCE_IDS.includes(id)), filtering:'selected_sources_only',
    dependency_note:'Research may consult the dated research snapshot as a fallback.'} : undefined;
  const terms = queryTerms(query), count = Math.max(1, Math.min(Number(limit) || 8, 20));
  if (!terms.length) return { query, generated_at: new Date().toISOString(), sources: [], ...(responseScope ? {response_scope:responseScope} : {}), warning: 'No searchable terms.' };
  const graphSearch=should('orion-graph') ? searchOrionGraph(terms,count).catch(()=>({id:'orion-graph',label:'Obsidian graph · Orion',type:'orion_remote_fts',status:'unavailable',reason:'orion_query_unavailable',results:[]})) : null;
  const repoSearch=should('orion-repositories') ? searchOrionRepositories(terms,count,{scope:repositoryScope}).catch(()=>({id:'orion-repositories',label:'Orion project source',type:'orion_remote_fts',status:'unavailable',search_scope:repositoryScope,reason:'repository_index_unavailable',results:[]})) : null;
  const liveMemory=should('orion-memory-vault') ? searchOrionMemory(terms,count).catch(()=>({id:'orion-memory-vault',label:'Memory vault · Orion snapshot',type:'orion_remote_fts',status:'unavailable',reason:'memory_snapshot_unavailable',results:[]})) : null;
  const engineeringBooks=should('orion-engineering-book-pages') ? searchOrionEngineeringBooks(terms,count).catch(()=>({id:'orion-engineering-book-pages',label:'Engineering books · Orion snapshot',type:'orion_remote_fts',status:'unavailable',reason:'book_snapshot_unavailable',results:[]})) : null;
  const resolved = await Promise.all(sources.filter(source=>should(source.id)).map(async source => {
    try { return await (source.type === 'spotlight' ? spotlightSearch(source, terms, count) : searchMemorySnapshot(terms, count)); }
    catch (error) { return { id: source.id, label: source.label, type: source.type, status: 'unavailable', reason: error.code || 'search_failed', results: [] }; }
  }));
  if (should('research') || should('orion-research')) try {
    const snapshot = await orionSnapshotSearch('research', terms, count);
    if (should('orion-research')) resolved.push(snapshot);
    const research = resolved.find(source => source.id === 'research');
    if (research && snapshot.results.length) {
      // Spotlight may be unavailable or silently omit notes. Merge the dated
      // index as an explicitly labeled fallback, without presenting its
      // excerpts as a live-file search or as complete vault coverage.
      const paths = new Set(research.results.map(result => result.path));
      const additions = snapshot.results.filter(result => !paths.has(result.path)).slice(0, Math.max(0, count - research.results.length));
      if (additions.length) {
        research.spotlight_status = research.status;
        research.status = 'partial';
        research.coverage = 'spotlight_plus_dated_research_snapshot_not_complete';
        research.snapshot_indexed_at = snapshot.indexed_at;
        research.results.push(...additions.map(result => ({...result,evidence:'orion_snapshot_research_fallback',snapshot_indexed_at:snapshot.indexed_at})));
      }
    }
  }
  catch (error) { if (should('orion-research')) resolved.push({ id: 'orion-research', label: 'Research vault · Orion snapshot', type: 'orion_fts_snapshot', status: 'unavailable', reason: error.code || error.message || 'search_failed', results: [] }); }
  if (should('orion-chatgpt-archive')) try { resolved.push(await orionSnapshotSearch('chatgpt-archive', terms, count)); }
  catch (error) { resolved.push({ id: 'orion-chatgpt-archive', label: 'ChatGPT archive · Orion snapshot', type: 'orion_fts_snapshot', status: 'unavailable', reason: error.code || error.message || 'search_failed', results: [] }); }
  if (should('orion-book-knowledge')) try { resolved.push(await orionSnapshotSearch('book-knowledge', terms, count)); }
  catch (error) { resolved.push({ id: 'orion-book-knowledge', label: 'Book and technique notes · Orion snapshot', type: 'orion_fts_snapshot', status: 'unavailable', reason: error.code || error.message || 'search_failed', results: [] }); }
  if (should('orion-claude-code-orion')) try { resolved.push(await orionSnapshotSearch('claude-code-orion', terms, count)); }
  catch (error) { resolved.push({ id: 'orion-claude-code-orion', label: 'Orion Claude Code sessions · Orion snapshot', type: 'orion_fts_snapshot', status: 'unavailable', reason: error.code || error.message || 'search_failed', results: [] }); }
  if (should('orion-claude-code-mac')) try { resolved.push(await orionSnapshotSearch('claude-code-mac', terms, count)); }
  catch (error) { resolved.push({ id: 'orion-claude-code-mac', label: 'Mac Claude Code sessions · Orion snapshot', type: 'orion_fts_snapshot', status: 'unavailable', reason: error.code || error.message || 'search_failed', results: [] }); }
  if (should('orion-engineering-pdf-pages')) try { resolved.push(await orionSnapshotSearch('engineering-pdf-pages', terms, count)); }
  catch (error) { resolved.push({ id: 'orion-engineering-pdf-pages', label: 'Engineering PDF pages · Orion snapshot', type: 'orion_fts_snapshot', status: 'unavailable', reason: error.code || error.message || 'search_failed', results: [] }); }
  if (graphSearch) resolved.push(await graphSearch);
  if (repoSearch) resolved.push(await repoSearch);
  if (liveMemory) resolved.push(await liveMemory);
  if (engineeringBooks) resolved.push(await engineeringBooks);
  if (should('chatgpt-archive')) try {
    const archive = await searchArchive(terms.join(' '), count);
    resolved.push(archive);
    const snapshot = resolved.find(source => source.id === 'orion-chatgpt-archive');
    if (snapshot?.status === 'available') snapshot.current_archive_coverage = { conversations: archive.conversations, coverage: archive.coverage, searchable_messages: archive.searchable_messages, observed_at: archive.observed_at, note: 'Current archive inventory; the Orion snapshot is separately dated.' };
  }
  catch { resolved.push({ id: 'chatgpt-archive', label: 'ChatGPT archive', type: 'private_local_fts', status: 'unavailable', reason: 'archive_unavailable', results: [] }); }
  if (should('chatgpt-archive-learnings')) try { resolved.push(await searchArchiveLearnings(terms.join(' '),{limit:count})); }
  catch { resolved.push({id:'chatgpt-archive-learnings',label:'ChatGPT archive learning candidates',type:'private_archive_heuristics',status:'unavailable',reason:'archive_learnings_unavailable',results:[]}); }
  if (should('learning-candidates')) try {
    const options={learningRoot},candidates = await searchSharedLearnings(terms.join(' '), options, count),state=await listSharedLearnings(options,1000);
    resolved.push({ id: 'learning-candidates', label: 'Shared learning candidates', type: 'bounded_local_records', status: 'available', coverage: 'candidate_records_only', vault_available:state.vault_available, pending_count:state.pending_count, pending_count_basis:state.pending_count_basis, pending_count_note:state.pending_count_note, results: candidates.map(c => ({ source_id: 'learning-candidates', candidate_id: c.id, path: c.path, title: c.title, snippet: c.lesson, evidence: 'unverified_candidate', recorded_at: c.recorded_at, project: c.project,storage:c.storage,sync_pending:c.sync_pending })) });
  } catch (error) { resolved.push({ id: 'learning-candidates', label: 'Shared learning candidates', status: 'unavailable', reason: error.code || 'search_failed', results: [] }); }
  return { query, generated_at: new Date().toISOString(), sources: resolved, ...(responseScope ? {response_scope:responseScope} : {}), warning: 'Search is incomplete by design; verify sources and freshness before relying on a result.' };
}

export async function getClaudeCodeSession(id, offset = 0, limit = 10000) {
  const sourceId = /^mac-/.test(id) ? 'claude-code-mac' : 'claude-code-orion';
  const {path,manifest} = await verifiedOrionSnapshot(sourceId);
  const result = await readClaudeCodeSnapshot(path,id,offset,limit,sourceId);
  return {...result, job_id:manifest.job_id, snapshot_artifact_sha256:manifest.sha256, coverage:sourceId === 'claude-code-mac' ? 'mac_staged_sessions_only_not_hosted_chats' : 'orion_local_claude_code_text_only_not_hosted_chats'};
}

export async function getEngineeringPdfPage(id, offset=0, limit=10000) {
  if(await ownsOrionEngineeringBookPage(id))return await readOrionEngineeringBook(id,{offset,limit});
  const {path,manifest}=await verifiedOrionSnapshot('engineering-pdf-pages');
  const result=await readEngineeringPdfPage(path,id,offset,limit);
  return {...result,job_id:manifest.job_id,snapshot_artifact_sha256:manifest.sha256,coverage:'selected_pdf_pages_text_only_no_ocr'};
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
