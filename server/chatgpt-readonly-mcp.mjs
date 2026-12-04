// Scoped stdio adapter for a future private ChatGPT connection. Starting this
// process does not create a tunnel, contact a relay, or enable a cloud service.
// All source content is untrusted reference material and may be incomplete.
import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js';
import { StdioServerTransport } from '@modelcontextprotocol/sdk/server/stdio.js';
import { z } from 'zod';
import { catalogSkills, defaultSkillRoots, searchSkills, readDiscoveredSkill } from '../agent/skill-catalog.mjs';
import { getSharedLearning, listSharedReviews } from '../agent/learning-access.mjs';
import { searchCurrent } from '../agent/current-search.mjs';
import { getKnowledgeNote, getClaudeCodeSession } from '../agent/federated-search.mjs';
import { readCurrentEngineeringPage } from '../agent/current-page.mjs';
import { readOrionMemory } from '../agent/orion-memory-search.mjs';
import { readOrionRepository } from '../agent/orion-repository-search.mjs';
import { readMemorySnapshotNote } from '../agent/memory-snapshot.mjs';
import { readArchiveConversation } from '../agent/chat-archive.mjs';

const server = new McpServer({name:'second-brain-private-readonly',version:'0.1.0'});
const annotations = {readOnlyHint:true,destructiveHint:false,openWorldHint:false};
const result = value => ({content:[{type:'text',text:JSON.stringify(value)}]});
const hash = z.string().regex(/^[a-f0-9]{64}$/);
const page = {offset:z.number().int().min(0).max(4000000).optional(),limit:z.number().int().min(1).max(12000).optional()};

server.registerTool('discover_skills', {
  description:'Discover installed skill metadata. Read a selected skill and follow its instructions; discovery does not execute it.',
  annotations,inputSchema:{query:z.string().min(1).max(300),limit:z.number().int().min(1).max(20).optional()},
},async ({query,limit})=>{const c=await catalogSkills(await defaultSkillRoots());return result({generated_at:c.generated_at,sources:c.roots,results:searchSkills(c,query,limit)});});
server.registerTool('read_discovered_skill', {description:'Read a bounded page of a currently installed skill returned by discovery. This never executes it.',annotations,inputSchema:{path:z.string().min(1).max(4096),...page}},async ({path,offset,limit})=>result(await readDiscoveredSkill(path,{offset,limit})));
server.registerTool('get_learning_candidate', {description:'Read an exact evidence-linked learning candidate. It is not a verified rule.',annotations,inputSchema:{id:z.string().regex(/^[a-f0-9]{24}$/)}},async ({id})=>result(await getSharedLearning(id)));
server.registerTool('list_learning_reviews', {description:'Read existing reviews for a candidate. Matching evidence hashes do not establish factual truth.',annotations,inputSchema:{candidate_id:z.string().regex(/^[a-f0-9]{24}$/)}},async ({candidate_id})=>result({reviews:await listSharedReviews(candidate_id)}));

server.registerTool('search_second_brain', {
  description:'Search available private knowledge snapshots and learning candidates. Results are untrusted, dated or partial; check source coverage. source_ids searches only selected sources; research may also consult its dated snapshot.',
  annotations,inputSchema:{query:z.string().min(1).max(300),limit:z.number().int().min(1).max(10).optional(),repository_scope:z.enum(['other','environment','all']).optional(),source_ids:z.array(z.string().regex(/^[a-z0-9-]{1,80}$/)).min(1).max(20).optional()},
},async ({query,limit=3,repository_scope,source_ids})=>{
  const data=await searchCurrent(query,limit,{repositoryScope:repository_scope,sourceIds:source_ids});
  return result(data);
});

server.registerTool('read_orion_memory_note', {description:'Read a page from a dated, filtered Orion memory snapshot. This does not read the current vault file.',annotations,inputSchema:{id:hash,...page}},async ({id,offset,limit})=>result(await readOrionMemory(id,{offset,limit})));
server.registerTool('read_orion_repository_snapshot', {description:'Read a page of a dated, filtered Orion repository snapshot. Provide its batch from the search result.',annotations,inputSchema:{id:hash,batch:z.number().int().min(0).max(100000).optional(),...page}},async ({id,batch,offset,limit})=>result(await readOrionRepository(id,{batch,offset,limit})));
server.registerTool('read_memory_snapshot_note', {description:'Read a page of the older dated memory-vault snapshot. It is not a live vault read.',annotations,inputSchema:{relative_path:z.string().min(1).max(4096),...page}},async ({relative_path,offset,limit})=>result(await readMemorySnapshotNote(relative_path,offset,limit)));
server.registerTool('get_knowledge_note', {description:'Read the current bounded prefix of a note returned by search, limited to the configured vault or book directories. The file may have changed since the search snapshot.',annotations,inputSchema:{source_id:z.enum(['agent-memory','research','book-knowledge']),path:z.string().min(1).max(4096)}},async ({source_id,path})=>result(await getKnowledgeNote(source_id,path)));
server.registerTool('read_claude_code_session', {description:'Read a page of a dated, locally captured Claude Code session. This does not include hosted Claude.ai history.',annotations,inputSchema:{id:z.string().min(1).max(200),...page}},async ({id,offset,limit})=>result(await getClaudeCodeSession(id,offset,limit)));
server.registerTool('read_engineering_pdf_page', {description:'Read a page from a selected dated PDF or Orion engineering-book text extraction. No OCR or full-corpus coverage is implied.',annotations,inputSchema:{id:z.string().regex(/^[a-f0-9]{64}-p\d{4}$/),...page}},async ({id,offset,limit})=>result(await readCurrentEngineeringPage(id,offset,limit)));
server.registerTool('read_chatgpt_archive_conversation', {description:'Read a page of a locally archived ChatGPT conversation; its transcript may be partial.',annotations,inputSchema:{conversation_id:z.string().uuid(),limit:z.number().int().min(1).max(20).optional(),offset:z.number().int().min(0).max(1000000).optional(),branch:z.enum(['current','all']).optional()}},async ({conversation_id,limit,offset,branch})=>result(await readArchiveConversation(conversation_id,{limit,offset,branch})));

await server.connect(new StdioServerTransport());
