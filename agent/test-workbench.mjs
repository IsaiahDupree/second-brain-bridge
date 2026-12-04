import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, mkdir, writeFile, symlink, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { request } from 'node:http';
import { catalogSkills, searchSkills, readDiscoveredSkill } from './skill-catalog.mjs';
import { createWorkbench, vaultStatus } from './workbench.mjs';
import { getKnowledgeNote, searchSecondBrain } from './federated-search.mjs';
import { searchCurrent } from './current-search.mjs';
import { recordLearning, getLearning } from './learning-store.mjs';

test('catalog reports missing roots, deduplicates aliases and ranks full task matches', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'brain-catalog-'));
  try {
    const root = join(dir, 'skills'); await mkdir(root);
    await mkdir(join(root, 'release'));
    await writeFile(join(root, 'release', 'SKILL.md'), '---\nname: app-store-ship\ndescription: Prepare and ship iOS apps for App Store release.\n---\n# Workflow\n');
    await mkdir(join(root, 'general'));
    await writeFile(join(root, 'general', 'SKILL.md'), '---\nname: testing\ndescription: Test hardware integrations.\n---\n');
    await mkdir(join(root, 'folded'));
    await writeFile(join(root, 'folded', 'SKILL.md'), '---\nname: field-guide\ndescription: >-\n  Locate helpful instructions\n  for specialized equipment.\nversion: 1\n---\n');
    await mkdir(join(root, 'invalid'));
    await writeFile(join(root, 'invalid', 'SKILL.md'), '# Missing frontmatter\n');
    await symlink(join(root, 'release'), join(root, 'alias'));
    const catalog = await catalogSkills([root, join(dir, 'missing')]);
    assert.equal(catalog.skills.length, 3);
    assert.equal(catalog.roots[0].invalid_metadata, 1);
    assert.equal(searchSkills(catalog, 'specialized equipment')[0].name, 'field-guide');
    assert.equal(catalog.skills.find(s => s.name === 'app-store-ship').aliases.length, 1);
    assert.equal(catalog.roots[1].available, false);
    assert.equal(searchSkills(catalog, 'please ship an app store release')[0].name, 'app-store-ship');
    assert.equal(searchSkills(catalog, 'app store release').some(s => s.name === 'testing'), false);
    assert.deepEqual(searchSkills(catalog, 'the and to'), []);
  } finally { await rm(dir, { recursive: true, force: true }); }
});

test('unavailable vault is explicit and does not create an index', async () => {
  const missing = join(tmpdir(), `missing-vault-${process.pid}-${Date.now()}`);
  const result = await vaultStatus({ id: 'missing', path: missing });
  assert.equal(result.available, false); assert.equal(result.index, null);
});

test('discovered skills can be read in bounded pages but paths outside roots are rejected', async () => {
  const dir=await mkdtemp(join(tmpdir(),'brain-skill-read-'));
  try {
    const root=join(dir,'skills'),skill=join(root,'release'); await mkdir(root); await mkdir(skill);
    const path=join(skill,'SKILL.md'),body='---\nname: test-release\ndescription: Ship a release safely.\n---\n# Action 🚀\n';
    await writeFile(path,body);
    const first=await readDiscoveredSkill(path,{roots:[root],limit:9});
    assert.equal(first.body,Array.from(body).slice(0,9).join(''));
    assert.equal(first.next_offset,9);
    const rest=await readDiscoveredSkill(path,{roots:[root],offset:first.next_offset});
    assert.equal(first.body+rest.body,body);
    assert.equal(rest.next_offset,null);
    assert.equal(first.sha256,rest.sha256);
    await assert.rejects(()=>readDiscoveredSkill('/etc/hosts',{roots:[root]}),/not in the current catalog/);
    const external=join(dir,'external'); await mkdir(external); await writeFile(join(external,'SKILL.md'),body);
    const alias=join(root,'outside'); await symlink(external,alias);
    await assert.rejects(()=>readDiscoveredSkill(join(alias,'SKILL.md'),{roots:[root]}),/outside installed roots/);
  } finally { await rm(dir,{recursive:true,force:true}); }
});

test('search falls back to the MCP implementation if the workbench is unavailable', async () => {
  const server = createWorkbench();
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const root = `http://127.0.0.1:${server.address().port}`;
  await new Promise(resolve => server.close(resolve));
  const result = await searchCurrent('second brain architecture', 1, {root});
  assert.equal(result.search_transport, 'local_mcp_fallback');
  assert.match(result.transport_warning, /reconnection/);
  assert.ok(result.sources.some(source => source.id === 'research'));
});

test('note reader rejects a real Markdown file outside the selected vault', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'brain-outside-'));
  try {
    const path = join(dir, 'outside.md'); await writeFile(path, '# Outside\n');
    await assert.rejects(() => getKnowledgeNote('research', path), /outside/);
    await assert.rejects(() => getKnowledgeNote('book-knowledge', path), /outside/);
  } finally { await rm(dir, { recursive: true, force: true }); }
});

test('federated candidate results identify the full learning record', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'brain-search-learning-'));
  const root = join(dir, 'Shared-Agent-Learnings');
  try {
    const created = await recordLearning({ title: 'Amber otter fixture', lesson: 'Record the observation', context: 'Bounded test', outcome: 'Saved', evidence: ['fixture reference'], agent: 'Test', project: 'Fixture' }, root);
    const response = await searchSecondBrain('amber otter fixture', 8, { learningRoot: root });
    const match = response.sources.find(source => source.id === 'learning-candidates').results[0];
    assert.equal(match.candidate_id, created.id);
    assert.equal(match.evidence, 'unverified_candidate');
    assert.equal((await getLearning(match.candidate_id, root)).context, 'Bounded test');
    const focused = await searchSecondBrain('amber otter fixture', 8, {learningRoot:root,sourceIds:['learning-candidates','not-a-source']});
    assert.deepEqual(focused.sources.map(source=>source.id),['learning-candidates']);
    assert.equal(focused.sources[0].results[0].candidate_id,created.id);
    assert.deepEqual(focused.response_scope.unreturned_source_ids,['not-a-source']);
    assert.equal(focused.response_scope.filtering,'selected_sources_only');
  } finally { await rm(dir, { recursive: true, force: true }); }
});

test('loopback workbench serves live catalog and rejects hostile hosts and writes', async () => {
  const server = createWorkbench();
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  try {
    const base = `http://127.0.0.1:${server.address().port}`;
    const health = await fetch(base + '/api/health'); assert.equal((await health.json()).ok, true);
    assert.equal((await fetch(base + '/api/search?q=test&limit=21')).status, 400);
    const proxied = await searchCurrent('second brain architecture', 1, {root:base, repositoryScope:'all'});
    assert.equal(proxied.search_transport, 'local_workbench');
    assert.ok(proxied.sources.some(source => source.id === 'research'));
    assert.ok(proxied.sources.every(source => !Array.isArray(source.results) || source.results.length <= 1));
    const focused = await searchCurrent('memory', 1, {root:base,sourceIds:['not-a-source']});
    assert.equal(focused.search_transport,'local_workbench');
    assert.deepEqual(focused.sources,[]);
    assert.deepEqual(focused.response_scope.unreturned_source_ids,['not-a-source']);
    assert.equal((await fetch(base + '/api/search?q=test&source_id=bad%2Fpath')).status,400);
    await assert.rejects(() => searchCurrent('test', 1, {root:'http://localhost:8842'}), /Invalid workbench endpoint/);
    const html = await fetch(base + '/'); assert.match(await html.text(), /Second Brain Workbench/);
    const status = await (await fetch(base + '/api/status')).json();
    assert.equal(status.sources.length, 2); assert.ok(status.catalog.count > 0);
    assert.deepEqual(status.agents.map(a => a.name), ['Codex', 'ChatGPT', 'Claude Code', 'Claude']);
    assert.ok(status.agents.every(a => ['unverified','observed','offline','error'].includes(a.state)));
    assert.ok(status.agents.filter(a => a.state !== 'unverified').every(a => a.observed_at));
    const learnings = await (await fetch(base + '/api/learnings')).json();
    assert.ok(Array.isArray(learnings.candidates));
    if (learnings.candidates.length) assert.ok(Array.isArray((await (await fetch(base + '/api/learning-reviews?id=' + learnings.candidates[0].id)).json()).reviews));
    const recall = await (await fetch(base + '/api/search?q=second%20brain%20architecture')).json();
    assert.ok(recall.sources.some(source => source.id === 'research' && source.results.some(note => note.title === 'Second Brain Architecture')));
    const research = recall.sources.find(source => source.id === 'research');
    const architecture = research.results.find(note => note.title === 'Second Brain Architecture');
    if (architecture.evidence === 'orion_snapshot_research_fallback') {
      assert.equal(research.status, 'partial');
      assert.equal(research.coverage, 'spotlight_plus_dated_research_snapshot_not_complete');
      assert.equal(architecture.snapshot_indexed_at, research.snapshot_indexed_at);
    }
    const note = await (await fetch(base + '/api/note?source_id=research&path=' + encodeURIComponent(architecture.path))).json();
    assert.equal(note.evidence, 'live_file');
    assert.match(note.body, /Prior research/);
    const skills = await (await fetch(base + '/api/skills?q=app%20store%20ship')).json();
    assert.ok(skills.results.some(s => s.name === 'app-store-ship'));
    const selected=skills.results.find(s=>s.name==='app-store-ship');
    const skillPage=await (await fetch(base+'/api/skill?path='+encodeURIComponent(selected.path))).json();
    assert.match(skillPage.body,/app.store/i); assert.equal(skillPage.evidence,'current_local_skill_file');
    assert.equal((await fetch(base+'/api/skill?path='+encodeURIComponent('/etc/hosts'))).status,500);
    assert.equal((await fetch(base+'/api/skill?path=x&offset=-1')).status,400);
    const hostileHost = await new Promise((resolve, reject) => {
      const req = request(base + '/api/status', { headers: { Host: 'attacker.example' } }, response => { response.resume(); resolve(response.statusCode); });
      req.on('error', reject); req.end();
    });
    assert.equal(hostileHost, 403);
    assert.equal((await fetch(base + '/api/status', { headers: { Origin: 'https://attacker.example' } })).status, 403);
    assert.equal((await fetch(base + '/api/status', { method: 'POST' })).status, 403);
  } finally { await new Promise(resolve => server.close(resolve)); }
});

test('workbench records and reviews candidates with a same-origin session token', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'brain-workbench-write-'));
  const root = join(dir, 'Shared-Agent-Learnings'), evidence = join(dir, 'evidence.txt');
  await writeFile(evidence, 'Evidence for a bounded fixture.');
  const server = createWorkbench({ learningRoot: root });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  try {
    const base = `http://127.0.0.1:${server.address().port}`;
    const token = (await (await fetch(base + '/api/session')).json()).token;
    const candidate = { title: 'Fixture learning', lesson: 'Verify evidence', context: 'Isolated test', outcome: 'Observed', evidence: [evidence], agent: 'Test', project: 'Fixture' };
    const send = (path, payload, origin = base, auth = token) => fetch(base + path, { method: 'POST', headers: { Origin: origin, 'Content-Type': 'application/json', 'X-Workbench-Token': auth }, body: JSON.stringify(payload) });
    assert.equal((await send('/api/learnings', candidate, 'https://attacker.example')).status, 403);
    assert.equal((await send('/api/learnings', candidate, base, 'wrong')).status, 403);
    const created = await (await send('/api/learnings', candidate)).json();
    assert.equal(created.status, 'candidate');
    assert.equal((await (await send('/api/learnings', candidate)).json()).duplicate, true);
    assert.equal((await (await fetch(base + '/api/learnings')).json()).candidates.length, 1);
    const learning=await (await fetch(base+'/api/learning?id='+created.id)).json();
    assert.equal(learning.context,'Isolated test');assert.equal(learning.status,'candidate');
    assert.equal((await fetch(base+'/api/learning?id=../bad')).status,400);
    const review = { candidate_id: created.id, disposition: 'supported', reviewer: 'Fixture reviewer', rationale: 'Checked file', evidence: [evidence] };
    assert.equal((await send('/api/learning-reviews', { ...review, evidence: ['/outside'] })).status, 400);
    assert.equal((await send('/api/learning-reviews', review)).status, 200);
    const reviews = await (await fetch(base + '/api/learning-reviews?id=' + created.id)).json();
    assert.equal(reviews.reviews[0].current_evidence[0].matches, true);
  } finally { await new Promise(resolve => server.close(resolve)); await rm(dir, { recursive: true, force: true }); }
});
