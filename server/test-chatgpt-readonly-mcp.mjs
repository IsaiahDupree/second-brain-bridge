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
    assert.deepEqual(listed.tools.map(x=>x.name).sort(),['discover_skills','get_knowledge_note','get_learning_candidate','list_learning_reviews','read_discovered_skill','read_chatgpt_archive_conversation','read_claude_code_session','read_engineering_pdf_page','read_memory_snapshot_note','read_orion_memory_note','read_orion_repository_snapshot','search_second_brain'].sort());
    assert.ok(listed.tools.every(tool=>tool.annotations?.readOnlyHint===true&&tool.annotations?.destructiveHint===false));
    const discovery=await client.callTool({name:'discover_skills',arguments:{query:'prepare ship app store',limit:10}});
    const skill=JSON.parse(discovery.content[0].text).results.find(x=>x.name==='app-store-ship');
    assert.ok(skill,'expected installed app-store-ship skill');
    const instructions=await client.callTool({name:'read_discovered_skill',arguments:{path:skill.path,limit:1000}});
    assert.notEqual(instructions.isError,true);
    assert.match(JSON.parse(instructions.content[0].text).body,/app.store/i);
    const invalid=await client.callTool({name:'read_discovered_skill',arguments:{path:'/etc/hosts'}});
    assert.equal(invalid.isError,true);
    const candidates=await client.callTool({name:'search_second_brain',arguments:{query:'focused second brain searches skip unrelated sources',limit:4,source_ids:['learning-candidates']}});
    const candidate=JSON.parse(candidates.content[0].text).sources[0].results.find(x=>x.title==='Focused second-brain searches skip unrelated sources');
    assert.ok(candidate,'expected saved learning candidate');
    const detail=await client.callTool({name:'get_learning_candidate',arguments:{id:candidate.candidate_id}});
    assert.equal(JSON.parse(detail.content[0].text).status,'candidate');
    const reviews=await client.callTool({name:'list_learning_reviews',arguments:{candidate_id:candidate.candidate_id}});
    assert.ok(Array.isArray(JSON.parse(reviews.content[0].text).reviews));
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
