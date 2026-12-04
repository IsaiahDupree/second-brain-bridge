import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp,mkdir,rename,rm,symlink,writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { getLearning,recordLearning } from './learning-store.mjs';
import { listReviews } from './learning-review.mjs';
import { recordSharedLearning,getSharedLearning,listSharedLearnings,searchSharedLearnings,reviewSharedLearning,listSharedReviews,syncLearningOutbox } from './learning-access.mjs';
import { startLearningSync } from './auto-learning-sync.mjs';

test('offline learning and review synchronize to the returning vault without overwrite',async()=>{
  const dir=await mkdtemp(join(tmpdir(),'offline-learning-'));
  try {
    const link=join(dir,'memory'),target=join(dir,'volume','vault');await symlink(target,link);
    const options={vaultRoot:join(link,'Shared-Agent-Learnings'),outboxParent:join(dir,'outbox')};
    const evidence=join(dir,'evidence.txt');await writeFile(evidence,'Actual source evidence.');
    const input={title:'Offline pump lesson',lesson:'Check source dates',context:'Drive unavailable',outcome:'Retained locally',evidence:[evidence],agent:'Test',project:'Pump'};
    const created=await recordSharedLearning(input,options);assert.equal(created.storage,'private_local_outbox');assert.equal(created.sync_pending,true);
    assert.equal((await getSharedLearning(created.id,options)).id,created.id);
    assert.equal((await listSharedLearnings(options)).pending_count,1);
    assert.equal((await searchSharedLearnings('pump',options))[0].id,created.id);
    const review=await reviewSharedLearning({candidate_id:created.id,disposition:'supported',reviewer:'Reviewer',rationale:'Checked',evidence:[evidence]},options);
    assert.equal((await listSharedReviews(created.id,options))[0].id,review.id);
    assert.equal((await syncLearningOutbox(options)).vault_available,false);
    await mkdir(target,{recursive:true});
    const sync=await syncLearningOutbox(options);assert.equal(sync.synced,1);assert.equal(sync.reviews_synced,1);assert.equal(sync.remaining,0);
    const restored=await getLearning(created.id,options.vaultRoot);assert.equal(restored.recorded_at,created.recorded_at);
    assert.equal((await listReviews(created.id,options.vaultRoot))[0].id,review.id);
    const duplicate=await recordSharedLearning(input,options);assert.equal(duplicate.duplicate,true);assert.equal(duplicate.storage,'memory_vault');
    assert.equal((await listSharedLearnings(options)).candidates.length,1);
    assert.equal((await listSharedLearnings(options)).pending_count,0);
    assert.equal((await syncLearningOutbox(options)).already_present,1);
    await rename(target,`${target}-offline`);
    const offlineAgain=await listSharedLearnings(options);
    assert.equal(offlineAgain.pending_count,1);
    assert.equal(offlineAgain.pending_count_basis,'outbox_records_requiring_vault_comparison');
    assert.match(offlineAgain.pending_count_note,/may already exist/);
    await rename(`${target}-offline`,target);
    const returned=await listSharedLearnings(options);
    assert.equal(returned.pending_count,0);
    assert.equal(returned.pending_count_basis,'records_or_reviews_missing_from_vault');
  } finally {await rm(dir,{recursive:true,force:true})}
});

test('a previously copied candidate still reports and syncs its pending review',async()=>{
  const dir=await mkdtemp(join(tmpdir(),'offline-review-'));
  try {
    const link=join(dir,'memory'),target=join(dir,'volume','vault');await symlink(target,link);
    const options={vaultRoot:join(link,'Shared-Agent-Learnings'),outboxParent:join(dir,'outbox')};
    const evidence=join(dir,'evidence.txt');await writeFile(evidence,'Reference.');
    const input={title:'Offline review',lesson:'Keep the review',context:'Disconnected',outcome:'Pending',evidence:[evidence],agent:'Test',project:'Brain'};
    const candidate=await recordSharedLearning(input,options);
    const review=await reviewSharedLearning({candidate_id:candidate.id,disposition:'supported',reviewer:'Reviewer',rationale:'Checked',evidence:[evidence]},options);
    await mkdir(target,{recursive:true});await recordLearning(input,options.vaultRoot);
    const status=await listSharedLearnings(options);assert.equal(status.pending_count,1);assert.equal(status.candidates[0].pending_reviews,1);
    assert.equal((await getSharedLearning(candidate.id,options)).sync_pending,true);
    const sync=await syncLearningOutbox(options);assert.equal(sync.reviews_synced,1);assert.equal(sync.remaining,0);
    assert.equal((await listReviews(candidate.id,options.vaultRoot))[0].id,review.id);
    assert.equal((await listSharedLearnings(options)).pending_count,0);
  } finally {await rm(dir,{recursive:true,force:true})}
});

test('drive return triggers automatic sync of a real offline candidate',async()=>{
  const dir=await mkdtemp(join(tmpdir(),'auto-learning-'));
  let watcher;
  try {
    const volume=join(dir,'volumes'),target=join(volume,'vault'),link=join(dir,'memory');
    await mkdir(volume);await symlink(target,link);
    const options={vaultRoot:join(link,'Shared-Agent-Learnings'),outboxParent:join(dir,'outbox')};
    const evidence=join(dir,'evidence.txt');await writeFile(evidence,'Actual source evidence.');
    const record=await recordSharedLearning({title:'Auto sync test',lesson:'Retain source evidence',context:'Offline vault',outcome:'Pending',evidence:[evidence],agent:'Test',project:'Brain'},options);
    watcher=startLearningSync({watchPath:volume,intervalMs:1000,debounceMs:20,options});
    assert.equal(watcher.status().watching,true);
    await mkdir(target);
    let found;
    for(let i=0;i<120;i++){
      try{found=await getLearning(record.id,options.vaultRoot);if(watcher.status().last_result?.vault_available)break}catch(error){if(error.code!=='ENOENT')throw error}
      await new Promise(resolve=>setTimeout(resolve,50));
    }
    assert.equal(found?.id,record.id);
    assert.equal((await listSharedLearnings(options)).pending_count,0);
    assert.equal(watcher.status().last_result?.vault_available,true);
  } finally {watcher?.close();await rm(dir,{recursive:true,force:true})}
});
