import test from 'node:test';
import assert from 'node:assert/strict';
import {Client} from '@modelcontextprotocol/sdk/client/index.js';
import {StdioClientTransport} from '@modelcontextprotocol/sdk/client/stdio.js';
import {fileURLToPath} from 'node:url';

test('private ChatGPT adapter exposes only read tools and reads a real snapshot', async () => {
  const transport=new StdioClientTransport({command:process.execPath,args:[fileURLToPath(new URL('./chatgpt-readonly-mcp.mjs',import.meta.url))],stderr:'pipe'});
  const client=new Client({name:'private-readonly-check',version:'1.0.0'});
  try {
    await client.connect(transport);
    const listed=await client.listTools();
    assert.deepEqual(listed.tools.map(x=>x.name).sort(),['discover_skills','get_knowledge_note','read_chatgpt_archive_conversation','read_claude_code_session','read_engineering_pdf_page','read_memory_snapshot_note','read_orion_memory_note','read_orion_repository_snapshot','search_second_brain'].sort());
    assert.ok(listed.tools.every(tool=>tool.annotations?.readOnlyHint===true&&tool.annotations?.destructiveHint===false));
    const found=await client.callTool({name:'search_second_brain',arguments:{query:'actual visual captures Obsidian screenshot preference',limit:4,source_ids:['orion-memory-vault']}});
    assert.notEqual(found.isError,true);
    const search=JSON.parse(found.content[0].text);
    assert.deepEqual(search.sources.map(s=>s.id),['orion-memory-vault']);
    const note=search.sources[0].results.find(x=>x.source_path==='owner-preferences/2026-11-27-session.md');
    assert.ok(note,'expected known snapshot note');
    const read=await client.callTool({name:'read_orion_memory_note',arguments:{id:note.note_id}});
    assert.notEqual(read.isError,true);
    const page=JSON.parse(read.content[0].text);
    assert.equal(page.read_mode,'orion_snapshot');assert.equal(page.live_source_read,false);
    assert.match(page.body,/actual capture/i);
    const denied=await client.callTool({name:'record_learning_candidate',arguments:{}}).catch(()=>null);
    assert.ok(denied===null||denied.isError===true);
  } finally {await client.close();}
});
