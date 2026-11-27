import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, readFile, writeFile, rm, symlink } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { recordLearning, getLearning, listLearnings, searchLearnings } from './learning-store.mjs';

test('evidence-backed candidates persist across reads, deduplicate, and reject tampering', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'learning-store-')), root = join(dir, 'Shared-Agent-Learnings');
  try {
    const candidate = { title: 'Local test lesson', lesson: 'Check the result.', context: 'Integration test.', outcome: 'Observed success.', evidence: ['/tmp/example-evidence'], agent: 'test', project: 'test' };
    await assert.rejects(() => recordLearning({ ...candidate, evidence: [] }, root), /evidence/);
    const created = await recordLearning(candidate, root);
    assert.equal(created.status, 'candidate'); assert.equal(created.duplicate, false);
    assert.deepEqual((await getLearning(created.id, root)).evidence, candidate.evidence);
    assert.equal((await recordLearning(candidate, root)).duplicate, true);
    assert.equal((await listLearnings(root)).length, 1);
    assert.equal((await searchLearnings('integration lesson', root))[0].id, created.id);
    const content = await readFile(created.path, 'utf8');
    await writeFile(created.path, content.replace('Observed success.', 'Unverified change.'));
    await assert.rejects(() => getLearning(created.id, root), /does not match/);
  } finally { await rm(dir, { recursive: true, force: true }); }
});

test('learning directory refuses symlink redirection', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'learning-link-'));
  try {
    const root = join(dir, 'Shared-Agent-Learnings'); await symlink(tmpdir(), root);
    await assert.rejects(() => listLearnings(root), /not a symlink/);
  } finally { await rm(dir, { recursive: true, force: true }); }
});
