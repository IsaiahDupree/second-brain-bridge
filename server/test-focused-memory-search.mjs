import test from 'node:test';
import assert from 'node:assert/strict';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js';
import { fileURLToPath } from 'node:url';

test('MCP search can limit returned sources and reports unknown IDs', async () => {
  const transport = new StdioClientTransport({command:process.execPath,args:[fileURLToPath(new URL('./local-skills-mcp.mjs',import.meta.url))],stderr:'pipe'});
  const client = new Client({name:'focused-memory-test',version:'1.0.0'});
  try {
    await client.connect(transport);
    const result = await client.callTool({name:'search_second_brain',arguments:{query:'actual Obsidian screenshots',limit:1,source_ids:['agent-memory','not-a-source']}});
    assert.notEqual(result.isError,true);
    const data = JSON.parse(result.content[0].text);
    assert.deepEqual(data.sources.map(source=>source.id),['agent-memory']);
    assert.deepEqual(data.response_scope.unreturned_source_ids,['not-a-source']);
    assert.equal(data.response_scope.filtering,'response_only_all_sources_were_searched');
    assert.ok(data.response_scope.omitted_source_count>0);
  } finally { await client.close(); }
});
