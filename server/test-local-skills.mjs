import test from 'node:test';
import assert from 'node:assert/strict';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js';
import { fileURLToPath } from 'node:url';

test('local MCP discovers real installed skill metadata over stdio', async () => {
  const transport = new StdioClientTransport({ command: process.execPath, args: [fileURLToPath(new URL('./local-skills-mcp.mjs', import.meta.url))], stderr: 'pipe' });
  const client = new Client({ name: 'local-skills-integration-test', version: '1.0.0' });
  try {
    await client.connect(transport);
    const { tools } = await client.listTools();
    assert.ok(tools.some(t => t.name === 'discover_skills'));
    const result = await client.callTool({ name: 'discover_skills', arguments: { query: 'app store ship', limit: 10 } });
    assert.notEqual(result.isError, true);
    const data = JSON.parse(result.content[0].text);
    assert.ok(data.results.some(item => item.name === 'app-store-ship'));
    const skill=data.results.find(item=>item.name==='app-store-ship');
    const skillBody=await client.callTool({name:'read_discovered_skill',arguments:{path:skill.path,limit:1000}});
    assert.notEqual(skillBody.isError,true);
    assert.match(JSON.parse(skillBody.content[0].text).body,/app.store/i);
    assert.ok(data.sources.some(source => source.available));
    const cached = await client.callTool({ name: 'discover_skills', arguments: { query: 'windsor instagram organic performance', limit: 20 } });
    assert.ok(JSON.parse(cached.content[0].text).results.some(item => item.availability === 'cached_plugin_unverified'));
    const folded = await client.callTool({ name: 'discover_skills', arguments: { query: 'grow youtube channel', limit: 20 } });
    assert.ok(JSON.parse(folded.content[0].text).results.some(item => item.name === 'youtube-long-form' && item.description.includes('growth engine')));
    const recall = await client.callTool({ name: 'search_second_brain', arguments: { query: 'second brain architecture', limit: 8 } });
    assert.notEqual(recall.isError, true);
    const memory = JSON.parse(recall.content[0].text);
    assert.ok(memory.sources.some(source => source.id === 'research' && source.results.some(note => note.title === 'Second Brain Architecture')));
    assert.ok(memory.sources.some(source => source.id === 'agent-memory' && source.coverage === 'dated_snapshot_not_current_vault'));
    const note = memory.sources.find(source => source.id === 'research').results.find(item => item.title === 'Second Brain Architecture');
    const read = await client.callTool({ name: 'get_knowledge_note', arguments: { source_id: 'research', path: note.path } });
    assert.match(JSON.parse(read.content[0].text).body, /Prior research/);
    const outside = await client.callTool({ name: 'get_knowledge_note', arguments: { source_id: 'research', path: '/etc/hosts' } });
    assert.equal(outside.isError, true);
  } finally { await client.close(); }
});
