import test from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdtemp, mkdir, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createInterface } from 'node:readline';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js';

// Both real processes use an isolated HOME, never the owner's real vault.
test('workbench and MCP share candidates and evidence reviews across processes', { timeout: 30000 }, async () => {
  const home = await mkdtemp(join(tmpdir(), 'shared-brain-loop-'));
  await mkdir(join(home, '.memory', 'vault'), { recursive: true });
  const evidence = join(home, 'evidence.txt');
  await writeFile(evidence, 'Fixture evidence for cross-process retrieval.');
  const entry = pathToFileURL(fileURLToPath(new URL('../agent/workbench.mjs', import.meta.url))).href;
  const code = `import {createWorkbench} from ${JSON.stringify(entry)}; const s=createWorkbench(); s.listen(0,'127.0.0.1',()=>console.log(s.address().port));`;
  const env = { ...process.env, HOME: home };
  const child = spawn(process.execPath, ['--input-type=module', '-e', code], { env, stdio: ['ignore', 'pipe', 'pipe'] });
  const lines = createInterface({ input: child.stdout });
  const client = new Client({ name: 'shared-brain-loop-test', version: '1.0.0' });
  let connected = false;
  try {
    const port = await new Promise((resolve, reject) => {
      lines.once('line', resolve); child.once('error', reject);
      child.once('exit', code => reject(new Error(`Workbench exited before ready: ${code}`)));
    });
    const base = `http://127.0.0.1:${Number(port)}`;
    const token = (await (await fetch(base + '/api/session')).json()).token;
    const candidate = { title: 'Amber otter fixture', lesson: 'Share the observed result', context: 'Isolated cross-process check', outcome: 'Confirmed', evidence: [evidence], agent: 'Workbench', project: 'Fixture' };
    const response = await fetch(base + '/api/learnings', { method: 'POST', headers: { Origin: base, 'Content-Type': 'application/json', 'X-Workbench-Token': token }, body: JSON.stringify(candidate) });
    assert.equal(response.status, 200);
    const created = await response.json();
    const transport = new StdioClientTransport({ command: process.execPath, args: [fileURLToPath(new URL('./local-skills-mcp.mjs', import.meta.url))], env, stderr: 'pipe' });
    await client.connect(transport); connected = true;
    const call = async (name, args) => {
      const result = await client.callTool({ name, arguments: args });
      assert.notEqual(result.isError, true, JSON.stringify(result));
      return JSON.parse(result.content[0].text);
    };
    const recalled = await call('search_learning_candidates', { query: 'amber otter fixture' });
    assert.equal(recalled[0].id, created.id);
    const federated = await call('search_second_brain', { query: 'amber otter fixture' });
    const candidateSource = federated.sources.find(source => source.id === 'learning-candidates');
    assert.equal(candidateSource.results[0].candidate_id, created.id);
    assert.equal((await call('get_learning_candidate', { id: created.id })).context, candidate.context);
    const review = await call('review_learning_candidate', { candidate_id: created.id, disposition: 'supported', reviewer: 'MCP fixture', rationale: 'Checked the fixture file', evidence: [evidence] });
    const listed = await (await fetch(base + '/api/learning-reviews?id=' + created.id)).json();
    assert.equal(listed.reviews[0].id, review.id);
    assert.equal(listed.reviews[0].current_evidence[0].matches, true);
    const other = await call('record_learning_candidate', { ...candidate, title: 'MCP-created fixture', agent: 'MCP' });
    const visible = await (await fetch(base + '/api/learnings')).json();
    assert.ok(visible.candidates.some(x => x.id === other.id));
  } finally {
    if (connected) await client.close();
    lines.close(); child.kill('SIGTERM');
    await new Promise(resolve => child.exitCode !== null ? resolve() : child.once('exit', resolve));
    await rm(home, { recursive: true, force: true });
  }
});
