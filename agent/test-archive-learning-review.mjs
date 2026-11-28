import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,readFile,rm,writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {searchArchiveLearnings,getArchiveLearning} from './chat-archive.mjs';
import {saveArchiveLearning,checkArchiveLearningSource} from './archive-learning-review.mjs';
import {getLearning} from './learning-store.mjs';
import {reviewLearning,listReviews} from './learning-review.mjs';
import {createWorkbench} from './workbench.mjs';

test('real archive candidate becomes an evidence-linked, reviewable pointer without copying its excerpt',async()=>{
  const page=await searchArchiveLearnings('',{limit:10});
  assert.ok(page.results.length>0,'the local archive must contain a real candidate');
  const source=page.results[0];
  const reference={conversation_id:source.conversation_id,message_id:source.message_id,kind:source.kind,start_offset:source.start_offset};
  assert.equal((await getArchiveLearning(reference)).snippet,source.snippet);
  const dir=await mkdtemp(join(tmpdir(),'archive-learning-review-'));
  try{
    const learningRoot=join(dir,'Shared-Agent-Learnings'),evidenceRoot=join(dir,'evidence');
    const options={agent:'Integration test',learningOptions:{learningRoot},evidenceRoot};
    const saved=await saveArchiveLearning(reference,options);
    const receipt=await readFile(saved.evidence_path,'utf8'),record=await getLearning(saved.candidate_id,learningRoot);
    assert.equal(saved.status,'candidate');assert.ok(record.evidence.includes(saved.evidence_path));
    assert.ok(!receipt.includes(source.snippet));assert.ok(!record.lesson.includes(source.snippet));
    assert.equal((await saveArchiveLearning(reference,options)).duplicate,true);
    assert.equal((await checkArchiveLearningSource(saved.candidate_id,options)).status,'source_matches');
    const review=await reviewLearning({candidate_id:saved.candidate_id,disposition:'needs_recheck',reviewer:'Integration test',rationale:'Pointer identity checked; source truth remains unverified.',evidence:[saved.evidence_path]},learningRoot);
    assert.equal((await listReviews(saved.candidate_id,learningRoot))[0].id,review.id);
    await assert.rejects(()=>saveArchiveLearning({...reference,conversation_id:'invalid'},options),/Invalid archive learning reference/);
    const server=createWorkbench({learningRoot,evidenceRoot});
    await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
    try{
      const base=`http://127.0.0.1:${server.address().port}`;
      const token=(await (await fetch(base+'/api/session')).json()).token;
      const post=origin=>fetch(base+'/api/chatgpt-learning-candidate',{method:'POST',headers:{Origin:origin,'Content-Type':'application/json','X-Workbench-Token':token},body:JSON.stringify(reference)});
      assert.equal((await post('https://attacker.example')).status,403);
      const response=await post(base);assert.equal(response.status,200);
      const viaUi=await response.json();assert.equal(viaUi.status,'candidate');
      assert.equal((await getLearning(viaUi.candidate_id,learningRoot)).status,'candidate');
      const check=await (await fetch(base+'/api/chatgpt-learning-check?id='+viaUi.candidate_id)).json();
      assert.equal(check.status,'source_matches');
    }finally{await new Promise(resolve=>server.close(resolve))}
    await writeFile(saved.evidence_path,receipt+'tampered');
    await assert.rejects(()=>checkArchiveLearningSource(saved.candidate_id,options),/receipt mismatch/);
  }finally{await rm(dir,{recursive:true,force:true})}
});
