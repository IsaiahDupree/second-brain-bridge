import test from 'node:test';
import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { mkdtemp, mkdir, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { promisify } from 'node:util';
import { fileURLToPath } from 'node:url';
import { queryOrionSnapshot } from './orion-fts.mjs';

test('read Orion-format FTS snapshot and reject wrong source identity', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'orion-fts-'));
  try {
    const vault = join(dir, 'vault'), output = join(dir, 'index.sqlite'); await mkdir(vault);
    await writeFile(join(vault, 'design.md'), '# Design\n\nEvidence supports the architecture decision.\n');
    await promisify(execFile)('python3', [fileURLToPath(new URL('../orion/build_index.py', import.meta.url)), '--source', vault, '--output', output, '--source-id', 'research']);
    const result = await queryOrionSnapshot(output, 'research', vault, ['architecture', 'evidence']);
    assert.equal(result.note_count, 1); assert.equal(result.results[0].title, 'Design');
    assert.equal(result.results[0].evidence, 'orion_snapshot');
    await assert.rejects(() => queryOrionSnapshot(output, 'agent-memory', vault, ['architecture']), /identity/);
    await assert.rejects(() => queryOrionSnapshot(output, 'research', vault, ['" OR *']), /Invalid search terms/);
    await writeFile(join(vault, 'damaged.md'), Buffer.concat([Buffer.from('# Damaged\n\nUnique evidence '), Buffer.from([0xff]), Buffer.from(' remains.\n')]));
    await promisify(execFile)('python3', [fileURLToPath(new URL('../orion/build_index.py', import.meta.url)), '--source', vault, '--output', output, '--source-id', 'research', '--replace-invalid-utf8']);
    const lossy = await queryOrionSnapshot(output, 'research', vault, ['unique']);
    assert.equal(lossy.lossy_notes, 1);
    assert.equal(lossy.results[0].encoding, 'utf8_replacement');
    assert.equal(lossy.results[0].replacement_count, 1);

  } finally { await rm(dir, { recursive: true, force: true }); }
});

test('conversation snapshots retain original title, identity and coverage', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'orion-chat-fts-'));
  try {
    const vault = join(dir, 'vault'), output = join(dir, 'index.sqlite');
    await mkdir(vault);
    const metadata = { conversation_id: 'c123', title: 'Original title', coverage: 'excerpt' };
    await writeFile(join(vault, 'c123.md'), `# Conversation\n\nMetadata: \`${JSON.stringify(metadata)}\`\n\nRecorded branch contains a distinctive retrieval phrase.\n`);
    await promisify(execFile)('python3', [fileURLToPath(new URL('../orion/build_index.py', import.meta.url)), '--source', vault, '--output', output, '--source-id', 'chatgpt-archive']);
    const result = await queryOrionSnapshot(output, 'chatgpt-archive', vault, ['distinctive']);
    assert.equal(result.results[0].title, 'Original title');
    assert.equal(result.results[0].archive_conversation_id, 'c123');
    assert.equal(result.results[0].archive_coverage, 'excerpt');
  } finally { await rm(dir, { recursive: true, force: true }); }
});
