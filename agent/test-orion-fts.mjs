import test from 'node:test';
import assert from 'node:assert/strict';
import { execFile } from 'node:child_process';
import { mkdtemp, mkdir, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { promisify } from 'node:util';
import { fileURLToPath } from 'node:url';
import { queryOrionSnapshot, readClaudeCodeSnapshot, readEngineeringPdfPage } from './orion-fts.mjs';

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

test('Claude Code snapshots retain provenance and paginate real session text', async () => {
  const dir = await mkdtemp(join(tmpdir(), 'orion-claude-fts-'));
  try {
    const vault = join(dir, 'vault'), output = join(dir, 'index.sqlite'); await mkdir(vault);
    const id = 'orion-0123456789abcdef01234567';
    const metadata = { machine:'orion', source_type:'claude_code_jsonl', source_sha256:'a'.repeat(64), source_relative_path:'project/01234567-0123-0123-0123-0123456789ab.jsonl', coverage:'text_blocks_only_all_recorded_branches' };
    const text = `# Claude Code session\r\n\r\nMetadata: \`${JSON.stringify(metadata)}\`\r\n\r\nDistinctive session content 🧠 continues.\r\n`;
    await writeFile(join(vault,id+'.md'),text);
    await promisify(execFile)('python3', [fileURLToPath(new URL('../orion/build_index.py', import.meta.url)), '--source', vault, '--output', output, '--source-id', 'claude-code-orion']);
    const search = await queryOrionSnapshot(output,'claude-code-orion',vault,['distinctive']);
    assert.equal(search.results[0].session_source,metadata.source_relative_path);
    let offset=0, body='';
    while(offset!==null) {const page=await readClaudeCodeSnapshot(output,id,offset,17);body+=page.body;offset=page.next_offset;}
    assert.equal(body,text);
    await assert.rejects(() => readClaudeCodeSnapshot(output,'../outside',0,10),/Invalid/);
    await assert.rejects(() => readClaudeCodeSnapshot(output,id,-1,10),/Invalid/);
  } finally { await rm(dir,{recursive:true,force:true}); }
});

test('Mac Claude Code sessions expose ordered parts with verified metadata', async () => {
  const dir=await mkdtemp(join(tmpdir(),'mac-claude-fts-'));
  try {
    const vault=join(dir,'vault'),output=join(dir,'index.sqlite');await mkdir(vault);
    const session='0123456789abcdef01234567';
    const metadata={machine:'mac',source_type:'claude_code_jsonl',source_sha256:'a'.repeat(64),source_relative_path:'project/session.jsonl',coverage:'text_blocks_only_all_recorded_branches',session_id:session,parts:2};
    for(const part of [1,2]) await writeFile(join(vault,`mac-${session}-part-${String(part).padStart(5,'0')}.md`),`# Session part ${part}\n\nMetadata: \`${JSON.stringify({...metadata,part})}\`\n\n${part===1?'turbine':'assembly'}\n`);
    await promisify(execFile)('python3',[fileURLToPath(new URL('../orion/build_index.py',import.meta.url)),'--source',vault,'--output',output,'--source-id','claude-code-mac']);
    const search=await queryOrionSnapshot(output,'claude-code-mac',vault,['turbine']);
    assert.equal(search.results[0].session_part,1);assert.equal(search.results[0].session_parts,2);
    const first=await readClaudeCodeSnapshot(output,`mac-${session}-part-00001`,0,10000,'claude-code-mac');
    assert.equal(first.next_part,`mac-${session}-part-00002`);
    const second=await readClaudeCodeSnapshot(output,first.next_part,0,10000,'claude-code-mac');
    assert.match(second.body,/assembly/);assert.equal(second.next_part,null);
    await assert.rejects(()=>readClaudeCodeSnapshot(output,`mac-${session}-part-00001`,0,10,'claude-code-orion'),/Invalid/);
  } finally {await rm(dir,{recursive:true,force:true});}
});

test('PDF-page search preserves page provenance and paginates indexed text', async () => {
  const dir=await mkdtemp(join(tmpdir(),'pdf-page-fts-'));
  try {
    const vault=join(dir,'vault'),output=join(dir,'index.sqlite');await mkdir(vault);
    const hash='b'.repeat(64),id=hash+'-p0002';
    const metadata={source_type:'pdf_page',source_sha256:hash,source_original_path:'/Users/example/engineering.pdf',page:2,document_pages:5,extraction_status:'text_extracted',coverage:'pdf_text_extraction_no_ocr'};
    const tick=String.fromCharCode(96),text='# Engineering — page 2\n\nMetadata: '+tick+JSON.stringify(metadata)+tick+'\n\nDistinctive telemetry evidence 🛰️.\n';
    await writeFile(join(vault,id+'.md'),text);
    await promisify(execFile)('python3',[fileURLToPath(new URL('../orion/build_index.py',import.meta.url)),'--source',vault,'--output',output,'--source-id','engineering-pdf-pages']);
    const search=await queryOrionSnapshot(output,'engineering-pdf-pages',vault,['telemetry']);
    assert.equal(search.results[0].pdf_page,2);assert.equal(search.results[0].pdf_source,metadata.source_original_path);
    let offset=0,body='';
    while(offset!==null){const page=await readEngineeringPdfPage(output,id,offset,37);body+=page.body;offset=page.next_offset;}
    assert.equal(body,text);
    await assert.rejects(()=>readEngineeringPdfPage(output,'../outside',0,10),/Invalid/);
    await assert.rejects(()=>readEngineeringPdfPage(output,hash+'-p0003',0,10),/not found/);
  } finally {await rm(dir,{recursive:true,force:true});}
});
