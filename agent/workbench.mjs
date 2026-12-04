// Local-only workbench. Candidate and review writes require a same-origin session.
// It does not refresh indexes or contact a relay.
import { createServer } from 'node:http';
import { createHash, randomBytes } from 'node:crypto';
import { existsSync, readFileSync } from 'node:fs';
import { realpath } from 'node:fs/promises';
import { homedir } from 'node:os';
import { join, dirname } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { catalogSkills, defaultSkillRoots, searchSkills, readDiscoveredSkill } from './skill-catalog.mjs';
import { listSharedLearnings, getSharedLearning, recordSharedLearning, listSharedReviews, reviewSharedLearning, syncLearningOutbox } from './learning-access.mjs';
import { searchSecondBrain, getKnowledgeNote, getClaudeCodeSession, getEngineeringPdfPage } from './federated-search.mjs';
import { readArchiveConversation, searchArchiveLearnings } from './chat-archive.mjs';
import { memorySnapshotStatus, readMemorySnapshotNote } from './memory-snapshot.mjs';
import { startLearningSync } from './auto-learning-sync.mjs';
import { saveArchiveLearning, checkArchiveLearningSource } from './archive-learning-review.mjs';
import { startEvidenceReplication } from './auto-evidence-replica.mjs';
import { startOutboxReplication } from './auto-outbox-replica.mjs';
import { verifyEvidenceReplica, restoreEvidenceReplica, repairEvidenceReplica } from './evidence-replica.mjs';
import { agentObservations } from './agent-observations.mjs';
import { readOrionRepository } from './orion-repository-search.mjs';
import { readOrionMemory } from './orion-memory-search.mjs';
import { browseOrionRepository } from './orion-repository-browser.mjs';
import { latestRetrievalDiagnostic } from './retrieval-diagnostic.mjs';
import { startLearningGraph } from './learning-graph.mjs';

const home = homedir();
let learningSync = null;
let evidenceReplication = null;
let outboxReplication = null;
let learningGraph = null;
const ui = readFileSync(join(dirname(fileURLToPath(import.meta.url)), 'workbench.html'));
const vaults = [
  { id: 'agent-memory', label: 'Agent memory vault', path: join(home, '.memory', 'vault') },
  { id: 'research', label: 'Research vault', path: join(home, 'Documents', 'obsidian_vault', 'new_vault') },
];

export async function vaultStatus(vault) {
  let root;
  try { root = await realpath(vault.path); }
  catch (error) {
    if (vault.id === 'agent-memory' && error.code === 'ENOENT') {
      try {
        const state = await memorySnapshotStatus({sourcePath:vault.path});
        return {...vault,available:false,error:'source_unavailable',index:{available:true,indexed_at:state.indexed_at,notes:state.notes,age_seconds:Math.max(0,Math.floor((Date.now()-Date.parse(state.indexed_at))/1000)),freshness:'offline_snapshot'}};
      } catch { /* The missing source and missing/unusable cache remain distinct from an empty vault. */ }
    }
    return { ...vault, available: false, error: error.code || 'unavailable', index: null };
  }
  const indexPath = join(home, 'Library', 'Application Support', 'SecondBrainBridge', createHash('sha256').update(root).digest('hex').slice(0, 20) + '.sqlite');
  const result = { ...vault, path: root, available: true, index: { available: false } };
  if (!existsSync(indexPath)) return result;
  try {
    const { DatabaseSync } = await import('node:sqlite');
    const db = new DatabaseSync(indexPath, { readOnly: true });
    try {
      const indexedAt = db.prepare("SELECT value FROM metadata WHERE key='indexed_at'").get()?.value || null;
      const count = db.prepare('SELECT count(*) AS n FROM notes').get().n;
      result.index = { available: true, indexed_at: indexedAt, notes: count,
        age_seconds: indexedAt ? Math.max(0, Math.floor((Date.now() - Date.parse(indexedAt)) / 1000)) : null,
        freshness: indexedAt && Date.now() - Date.parse(indexedAt) < 900000 ? 'recent_snapshot' : 'stale_or_uninitialized' };
    } finally { db.close(); }
  } catch (error) { result.index = { available: false, error: error.code || 'index_unreadable' }; }
  return result;
}

export async function snapshot() {
  const [catalog, sources, agents] = await Promise.all([defaultSkillRoots().then(catalogSkills), Promise.all(vaults.map(vaultStatus)), agentObservations()]);
  return { generated_at: new Date().toISOString(), sources, catalog: { count: catalog.skills.length, roots: catalog.roots },
    agents, limitations: ['Index timestamps describe snapshots, not current vault coverage.', 'Agent observations are dated, not live health checks. This view does not refresh indexes, execute skills, or verify remote agents.'] };
}

export function createWorkbench({ learningRoot, evidenceRoot } = {}) {
  const token = randomBytes(32).toString('hex');
  return createServer(async (req, res) => {
    const host = String(req.headers.host || '').toLowerCase();
    const post = req.method === 'POST';
    if (!/^(localhost|127\.0\.0\.1)(:\d+)?$/.test(host) || (!post && (req.method !== 'GET' || req.headers.origin)) ||
        (post && (req.headers.origin !== `http://${host}` || req.headers['x-workbench-token'] !== token || req.headers['content-type'] !== 'application/json'))) {
      res.writeHead(403, { 'Content-Type': 'text/plain', 'Cache-Control': 'no-store' }); return res.end('Forbidden');
    }
    const url = new URL(req.url, `http://${host}`);
    const headers = { 'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff', 'Content-Security-Policy': "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'", 'Referrer-Policy': 'no-referrer' };
    try {
      if (post) {
        if (!['/api/learnings', '/api/learning-reviews','/api/learning-sync','/api/chatgpt-learning-candidate','/api/evidence-replication-sync','/api/evidence-replica-restore','/api/evidence-replica-repair'].includes(url.pathname)) { res.writeHead(404, headers); return res.end(); }
        let body = '';
        for await (const chunk of req) { body += chunk; if (Buffer.byteLength(body) > 16384) { res.writeHead(413, headers); return res.end(); } }
        try {
          const input = JSON.parse(body);
          if(url.pathname==='/api/evidence-replication-sync'&&!evidenceReplication)throw new Error('Replication scheduler unavailable');
          const result = url.pathname === '/api/learnings' ? await recordSharedLearning(input, {learningRoot}) : url.pathname === '/api/learning-reviews' ? await reviewSharedLearning(input, {learningRoot}) : url.pathname === '/api/chatgpt-learning-candidate' ? await saveArchiveLearning(input,{learningOptions:{learningRoot},evidenceRoot}) : url.pathname === '/api/evidence-replication-sync' ? await evidenceReplication?.trigger() : url.pathname === '/api/evidence-replica-restore' ? await restoreEvidenceReplica(input.candidate_id,{learningRoot}) : url.pathname === '/api/evidence-replica-repair' ? await repairEvidenceReplica(input.candidate_id,{learningRoot}) : await syncLearningOutbox({learningRoot});
          if(url.pathname==='/api/chatgpt-learning-candidate'&&!learningRoot&&!evidenceRoot)void evidenceReplication?.trigger();
          if(['/api/learnings','/api/learning-reviews','/api/chatgpt-learning-candidate'].includes(url.pathname)&&!learningRoot&&!evidenceRoot){void outboxReplication?.trigger();void learningGraph?.trigger()}
          res.writeHead(200, { ...headers, 'Content-Type': 'application/json' }); return res.end(JSON.stringify(result));
        } catch { res.writeHead(400, { ...headers, 'Content-Type': 'application/json' }); return res.end(JSON.stringify({ error: 'Invalid record or evidence; check the required fields and local file paths.' })); }
      }
      if (url.pathname === '/api/session') { res.writeHead(200, { ...headers, 'Content-Type': 'application/json' }); return res.end(JSON.stringify({ token })); }
      if (url.pathname === '/') { res.writeHead(200, { ...headers, 'Content-Type': 'text/html; charset=utf-8' }); return res.end(ui); }
      if (url.pathname === '/api/health') { res.writeHead(200, { ...headers, 'Content-Type': 'application/json' }); return res.end(JSON.stringify({ ok: true, service: 'second-brain-workbench', search_api: 2, engineering_page_api: 1 })); }
      if (url.pathname === '/api/retrieval-diagnostic') { const data=await latestRetrievalDiagnostic(); res.writeHead(200, { ...headers, 'Content-Type': 'application/json' }); return res.end(JSON.stringify({diagnostic:data})); }
      if (url.pathname === '/api/learning-sync-status') { res.writeHead(200, { ...headers, 'Content-Type': 'application/json' }); return res.end(JSON.stringify(learningSync?.status() || {enabled:false})); }
      if (url.pathname === '/api/evidence-replication-status') { res.writeHead(200, { ...headers, 'Content-Type': 'application/json' }); return res.end(JSON.stringify(evidenceReplication?.status() || {enabled:false})); }
      if (url.pathname === '/api/outbox-replication-status') { res.writeHead(200, { ...headers, 'Content-Type': 'application/json' }); return res.end(JSON.stringify(outboxReplication?.status() || {enabled:false})); }
      if (url.pathname === '/api/learning-graph-status') { res.writeHead(200, { ...headers, 'Content-Type': 'application/json' }); return res.end(JSON.stringify(learningGraph?.status() || {enabled:false})); }
      if (url.pathname === '/api/status') { const data = await snapshot(); res.writeHead(200, { ...headers, 'Content-Type': 'application/json' }); return res.end(JSON.stringify(data)); }
      if (url.pathname === '/api/learnings') { const data = await listSharedLearnings({learningRoot}, 20); res.writeHead(200, { ...headers, 'Content-Type': 'application/json' }); return res.end(JSON.stringify(data)); }
      if (url.pathname === '/api/learning') { const id=url.searchParams.get('id')||''; if(!/^[a-f0-9]{24}$/.test(id)){res.writeHead(400,headers);return res.end('Invalid id')} const data=await getSharedLearning(id,{learningRoot}); res.writeHead(200,{...headers,'Content-Type':'application/json'});return res.end(JSON.stringify(data)); }
      if (url.pathname === '/api/learning-reviews') { const id = url.searchParams.get('id') || ''; if (!/^[a-f0-9]{24}$/.test(id)) { res.writeHead(400, headers); return res.end('Invalid id'); } const reviews = await listSharedReviews(id, {learningRoot}); res.writeHead(200, { ...headers, 'Content-Type': 'application/json' }); return res.end(JSON.stringify({ reviews })); }
      if (url.pathname === '/api/search') { const repositoryScope=url.searchParams.get('repository_scope')||'other', rawLimit=url.searchParams.get('limit')||'8', ids=url.searchParams.getAll('source_id'); if(!['other','environment','all'].includes(repositoryScope)||!/^([1-9]|1[0-9]|20)$/.test(rawLimit)||ids.length>20||ids.some(id=>!/^[a-z0-9-]{1,80}$/.test(id))){res.writeHead(400,headers);return res.end('Invalid search scope or limit')} const data = await searchSecondBrain((url.searchParams.get('q') || '').slice(0, 300),Number(rawLimit),{repositoryScope,sourceIds:ids.length?ids:undefined}); res.writeHead(200, { ...headers, 'Content-Type': 'application/json' }); return res.end(JSON.stringify(data)); }
      if (url.pathname === '/api/chatgpt-conversation') { const data = await readArchiveConversation(url.searchParams.get('id') || '', { limit: 10, offset: Number(url.searchParams.get('offset') || 0), branch: url.searchParams.get('branch') || 'current' }); res.writeHead(200, { ...headers, 'Content-Type': 'application/json' }); return res.end(JSON.stringify(data)); }
      if (url.pathname === '/api/orion-repository-note') { const data = await readOrionRepository(url.searchParams.get('id') || '', {batch:Number(url.searchParams.get('batch')||0),offset:Number(url.searchParams.get('offset')||0)}); res.writeHead(200, { ...headers, 'Content-Type': 'application/json' }); return res.end(JSON.stringify(data)); }
      if (url.pathname === '/api/orion-memory-note') { const data = await readOrionMemory(url.searchParams.get('id') || '', {offset:Number(url.searchParams.get('offset')||0)}); res.writeHead(200, { ...headers, 'Content-Type': 'application/json' }); return res.end(JSON.stringify(data)); }
      if (url.pathname === '/api/repository-folder') { const data = await browseOrionRepository(url.searchParams.get('id') || '', {offset:Number(url.searchParams.get('offset')||0),limit:50,scope:url.searchParams.get('scope')||'other'}); res.writeHead(200, { ...headers, 'Content-Type': 'application/json' }); return res.end(JSON.stringify(data)); }
      if (url.pathname === '/api/chatgpt-learnings') { const data = await searchArchiveLearnings((url.searchParams.get('q') || '').slice(0,300),{limit:10,offset:Number(url.searchParams.get('offset') || 0)}); res.writeHead(200, { ...headers, 'Content-Type': 'application/json' }); return res.end(JSON.stringify(data)); }
      if (url.pathname === '/api/chatgpt-learning-check') { const data = await checkArchiveLearningSource(url.searchParams.get('id') || '',{learningOptions:{learningRoot},evidenceRoot}); res.writeHead(200, { ...headers, 'Content-Type': 'application/json' }); return res.end(JSON.stringify(data)); }
      if (url.pathname === '/api/evidence-replica-verify') { const data = await verifyEvidenceReplica(url.searchParams.get('id') || '',{learningRoot}); res.writeHead(200, { ...headers, 'Content-Type': 'application/json' }); return res.end(JSON.stringify(data)); }
      if (url.pathname === '/api/claude-code-session') { const data = await getClaudeCodeSession(url.searchParams.get('id') || '', Number(url.searchParams.get('offset') || 0), 10000); res.writeHead(200, { ...headers, 'Content-Type': 'application/json' }); return res.end(JSON.stringify(data)); }
      if (url.pathname === '/api/engineering-pdf-page') { const id=url.searchParams.get('id')||'',rawOffset=url.searchParams.get('offset')||'0',rawLimit=url.searchParams.get('limit')||'10000'; if(!/^[a-f0-9]{64}-p\d{4}$/.test(id)||!/^\d{1,7}$/.test(rawOffset)||Number(rawOffset)>4194304||!/^\d{1,5}$/.test(rawLimit)||Number(rawLimit)<1||Number(rawLimit)>12000){res.writeHead(400,headers);return res.end('Invalid PDF page parameters')} const data = await getEngineeringPdfPage(id,Number(rawOffset),Number(rawLimit)); res.writeHead(200, { ...headers, 'Content-Type': 'application/json' }); return res.end(JSON.stringify(data)); }
      if (url.pathname === '/api/memory-snapshot-note') { const data = await readMemorySnapshotNote(url.searchParams.get('path') || '', Number(url.searchParams.get('offset') || 0), 10000); res.writeHead(200, { ...headers, 'Content-Type': 'application/json' }); return res.end(JSON.stringify(data)); }
      if (url.pathname === '/api/note') { const note = await getKnowledgeNote(url.searchParams.get('source_id'), url.searchParams.get('path')); res.writeHead(200, { ...headers, 'Content-Type': 'application/json' }); return res.end(JSON.stringify(note)); }
      if (url.pathname === '/api/skill') { const raw=url.searchParams.get('offset')||'0'; if(!/^\d{1,7}$/.test(raw)){res.writeHead(400,headers);return res.end('Invalid offset')} const data=await readDiscoveredSkill(url.searchParams.get('path')||'',{offset:Number(raw),limit:12000}); res.writeHead(200,{...headers,'Content-Type':'application/json'}); return res.end(JSON.stringify(data)); }
      if (url.pathname === '/api/skills') {
        const catalog = await catalogSkills(await defaultSkillRoots());
        const query = (url.searchParams.get('q') || '').slice(0, 300);
        res.writeHead(200, { ...headers, 'Content-Type': 'application/json' });
        return res.end(JSON.stringify({ generated_at: catalog.generated_at, total: catalog.skills.length, results: query ? searchSkills(catalog, query, 30) : catalog.skills.slice(0, 30) }));
      }
      res.writeHead(404, { ...headers, 'Content-Type': 'text/plain' }); res.end('Not found');
    } catch { res.writeHead(500, { ...headers, 'Content-Type': 'application/json' }); res.end(JSON.stringify({ error: 'Local data could not be read' })); }
  });
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const port = Number(process.env.SECONDBRAIN_WORKBENCH_PORT || 8842);
  if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error('Invalid port');
  createWorkbench().listen(port, '127.0.0.1', () => {
    learningSync=startLearningSync();
    evidenceReplication=startEvidenceReplication();
    outboxReplication=startOutboxReplication();
    learningGraph=startLearningGraph();
    console.log(`Second Brain Workbench: http://127.0.0.1:${port}`);
  });
}
