// Explicit live integration test: requires the registered private Orion books.
import test from 'node:test';
import assert from 'node:assert/strict';
import { searchSecondBrain,getEngineeringPdfPage } from '../agent/federated-search.mjs';
import { readCurrentEngineeringPage } from '../agent/current-page.mjs';
import { createWorkbench } from '../agent/workbench.mjs';
import {Client} from '@modelcontextprotocol/sdk/client/index.js';
import {StdioClientTransport} from '@modelcontextprotocol/sdk/client/stdio.js';
import {fileURLToPath} from 'node:url';

test('registered engineering books are searchable and source pages are readable',async()=>{
  const response=await searchSecondBrain('thermodynamics entropy',3,{sourceIds:['orion-engineering-book-pages']});
  const source=response.sources.find(x=>x.id==='orion-engineering-book-pages');
  assert.equal(source.status,'available');assert.equal(source.counts.documents,3);
  assert.equal(source.counts.pages,source.counts.text_pages+source.counts.empty_pages+source.counts.failed_pages);
  assert.ok(source.results.length>0);
  const result=await getEngineeringPdfPage(source.results[0].page_id,0,300);
  assert.equal(result.id,source.results[0].page_id);assert.equal(result.read_mode,'orion_snapshot');
  assert.equal(result.source.source_machine,'orion');assert.ok(result.source.page>=1);
  for(const id of [
    '89c9857b671dd9c5a8e16c3bd74163a4157cb845b77d5c8cc250f0c75526cd78-p0004',
    '6d3e342f5280ff2367f6da30e7b57bb8ae2c806013b49969b4b33f957cbb5f9e-p0001',
    '64c48968eb85dc9f8b1cb5f139b9fdd7cb91eda4cc20e55937310fcbe3132c07-p0005',
  ]){
    const page=await getEngineeringPdfPage(id,0,100);
    assert.equal(page.id,id);assert.equal(page.source.extraction_status,'text_extracted');assert.ok(page.body.length>0);
  }
  await assert.rejects(()=>getEngineeringPdfPage('../../outside',0,100));
});

test('workbench page reader preserves bounds and falls back when offline',async()=>{
  const id='89c9857b671dd9c5a8e16c3bd74163a4157cb845b77d5c8cc250f0c75526cd78-p0004';
  const server=createWorkbench();await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  const root=`http://127.0.0.1:${server.address().port}`;
  try{
    const first=await readCurrentEngineeringPage(id,0,30,{root});
    assert.equal(first.reader_transport,'local_workbench');assert.equal(first.offset,0);assert.equal(Array.from(first.body).length,30);assert.equal(first.next_offset,30);
    const second=await readCurrentEngineeringPage(id,first.next_offset,30,{root});
    const direct=await getEngineeringPdfPage(id,0,60);
    assert.equal(first.body+second.body,direct.body);assert.deepEqual(first.source,direct.source);
    assert.equal((await fetch(`${root}/api/engineering-pdf-page?id=${id}&limit=12001`)).status,400);
    assert.equal((await fetch(`${root}/api/engineering-pdf-page?id=${id}&offset=-1`)).status,400);
    await assert.rejects(()=>readCurrentEngineeringPage(id,0,5,{root:'http://localhost:8842'}),/Invalid workbench endpoint/);
  }finally{await new Promise(resolve=>server.close(resolve))}
  const fallback=await readCurrentEngineeringPage(id,0,30,{root});
  assert.equal(fallback.reader_transport,'local_mcp_fallback');assert.match(fallback.transport_warning,/reconnection/);assert.equal(Array.from(fallback.body).length,30);
});

test('fresh local MCP adapters read an engineering page through the running workbench',async()=>{
  const id='89c9857b671dd9c5a8e16c3bd74163a4157cb845b77d5c8cc250f0c75526cd78-p0004';
  for(const script of ['local-skills-mcp.mjs','chatgpt-readonly-mcp.mjs']){
    const transport=new StdioClientTransport({command:process.execPath,args:[fileURLToPath(new URL('./'+script,import.meta.url))],stderr:'pipe'});
    const client=new Client({name:'engineering-page-check',version:'1.0.0'});
    try{
      await client.connect(transport);
      const result=await client.callTool({name:'read_engineering_pdf_page',arguments:{id,offset:10,limit:25}});
      assert.notEqual(result.isError,true);const page=JSON.parse(result.content[0].text);
      assert.equal(page.id,id);assert.equal(page.offset,10);assert.equal(Array.from(page.body).length,25);
      assert.equal(page.reader_transport,'local_workbench');assert.equal(page.source.source_machine,'orion');
    }finally{await client.close()}
  }
});
