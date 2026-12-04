// Explicit live integration test: requires the registered private Orion books.
import test from 'node:test';
import assert from 'node:assert/strict';
import { searchSecondBrain,getEngineeringPdfPage } from '../agent/federated-search.mjs';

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
