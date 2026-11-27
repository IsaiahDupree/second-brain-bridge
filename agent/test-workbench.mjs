import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, mkdir, writeFile, symlink, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { request } from 'node:http';
import { catalogSkills, searchSkills } from './skill-catalog.mjs';
import { createWorkbench, vaultStatus } from './workbench.mjs';
import { getKnowledgeNote } from './federated-search.mjs';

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

test('note reader rejects a real Markdown file outside the selected vault', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'brain-outside-'));
  try {
    const path = join(dir, 'outside.md'); await writeFile(path, '# Outside\n');
    await assert.rejects(() => getKnowledgeNote('research', path), /outside/);
  } finally { await rm(dir, { recursive: true, force: true }); }
});

test('loopback workbench serves live catalog and rejects hostile hosts and writes', async () => {
  const server = createWorkbench();
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  try {
    const base = `http://127.0.0.1:${server.address().port}`;
    const health = await fetch(base + '/api/health'); assert.equal((await health.json()).ok, true);
    const html = await fetch(base + '/'); assert.match(await html.text(), /Second Brain Workbench/);
    const status = await (await fetch(base + '/api/status')).json();
    assert.equal(status.sources.length, 2); assert.ok(status.catalog.count > 0);
    assert.ok(status.agents.every(a => a.state === 'not_tested_here'));
    const learnings = await (await fetch(base + '/api/learnings')).json();
    assert.ok(Array.isArray(learnings.candidates));
    if (learnings.candidates.length) assert.ok(Array.isArray((await (await fetch(base + '/api/learning-reviews?id=' + learnings.candidates[0].id)).json()).reviews));
    const recall = await (await fetch(base + '/api/search?q=second%20brain%20architecture')).json();
    assert.ok(recall.sources.some(source => source.id === 'research' && source.results.some(note => note.title === 'Second Brain Architecture')));
    const architecture = recall.sources.find(source => source.id === 'research').results.find(note => note.title === 'Second Brain Architecture');
    const note = await (await fetch(base + '/api/note?source_id=research&path=' + encodeURIComponent(architecture.path))).json();
    assert.match(note.body, /Prior research/);
    const skills = await (await fetch(base + '/api/skills?q=app%20store%20ship')).json();
    assert.ok(skills.results.some(s => s.name === 'app-store-ship'));
    const hostileHost = await new Promise((resolve, reject) => {
      const req = request(base + '/api/status', { headers: { Host: 'attacker.example' } }, response => { response.resume(); resolve(response.statusCode); });
      req.on('error', reject); req.end();
    });
    assert.equal(hostileHost, 403);
    assert.equal((await fetch(base + '/api/status', { headers: { Origin: 'https://attacker.example' } })).status, 403);
    assert.equal((await fetch(base + '/api/status', { method: 'POST' })).status, 403);
  } finally { await new Promise(resolve => server.close(resolve)); }
});
