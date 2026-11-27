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
    assert.ok(data.sources.some(source => source.available));
  } finally { await client.close(); }
});
