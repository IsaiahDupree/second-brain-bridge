// Durable learning access when the owner's removable memory vault is offline.
// The outbox is private and additive; synchronization never overwrites records.
import { lstat, mkdir, readFile, realpath } from 'node:fs/promises';
import { homedir } from 'node:os';
import { dirname, join } from 'node:path';
import { createRecord } from './atomic-record.mjs';
import { defaultLearningRoot, recordLearning, getLearning, listLearnings, searchLearnings } from './learning-store.mjs';
import { listReviews, reviewLearning } from './learning-review.mjs';

const defaultOutboxParent=()=>join(homedir(),'Library','Application Support','SecondBrainBridge','learning-outbox');
const opts=o=>({vaultRoot:o?.learningRoot||o?.vaultRoot||defaultLearningRoot(),outboxParent:o?.outboxParent||defaultOutboxParent(),explicit:!!o?.learningRoot});
const rootOf=o=>join(o.outboxParent,'Shared-Agent-Learnings');

async function vaultAvailable(root) {
  try {await realpath(dirname(root));return true;}
  catch(error) {if(error.code==='ENOENT')return false;throw error;}
}

async function ensurePrivateDir(path,create) {
  if(create){try{await mkdir(path,{mode:0o700})}catch(error){if(error.code!=='EEXIST')throw error}}
  const info=await lstat(path);
  if(!info.isDirectory()||info.isSymbolicLink()||info.uid!==process.getuid()||(info.mode&0o077))throw new Error('Unsafe learning outbox directory');
}

async function outboxRoot(o,create=false) {
  try{await ensurePrivateDir(dirname(o.outboxParent),create)}catch(error){if(!create&&error.code==='ENOENT')return null;throw error}
  try{await ensurePrivateDir(o.outboxParent,create)}catch(error){if(!create&&error.code==='ENOENT')return null;throw error}
  return rootOf(o);
}

async function existing(root,id) {
  try{return await getLearning(id,root)}catch(error){if(error.code==='ENOENT')return null;throw error}
}

async function unsyncedReviewCount(id,box,vaultRoot) {
  const [local,remote]=await Promise.all([listReviews(id,box),listReviews(id,vaultRoot)]);
  return local.filter(x=>!remote.some(y=>y.id===x.id)).length;
}

export async function syncLearningOutbox(options={}) {
  const o=opts(options);
  if(o.explicit)throw new Error('Explicit test roots are not synchronized');
  if(!await vaultAvailable(o.vaultRoot))return {vault_available:false,synced:0,already_present:0,reviews_synced:0,remaining:null};
  const box=await outboxRoot(o,false);
  if(!box)return {vault_available:true,synced:0,already_present:0,reviews_synced:0,remaining:0};
  const candidates=await listLearnings(box,1000);
  let synced=0,already=0,reviewsSynced=0;
  const parent=await realpath(dirname(o.vaultRoot)),destination=join(parent,'Shared-Agent-Learnings');
  try{await mkdir(destination,{mode:0o700})}catch(error){if(error.code!=='EEXIST')throw error}
  const info=await lstat(destination);
  if(!info.isDirectory()||info.isSymbolicLink())throw new Error('Unsafe vault learning directory');
  const work=[];
  for(const candidate of candidates){
    const target=await existing(o.vaultRoot,candidate.id),reviews=await listReviews(candidate.id,box);
    const targetReviews=target?await listReviews(candidate.id,o.vaultRoot):[];
    if(!target||reviews.some(x=>!targetReviews.some(y=>y.id===x.id)))work.push({candidate,reviews});else already++;
  }
  const batch=work.slice(0,100);
  for(const {candidate,reviews} of batch){
    const source=await getLearning(candidate.id,box),raw=await readFile(source.path,'utf8');
    const dest=join(destination,`${candidate.id}.md`);
    const created=await createRecord(dest,raw);
    await getLearning(candidate.id,o.vaultRoot); // Verify an existing or newly copied record.
    if(created)synced++;else already++;
    if(reviews.length){
      const dir=join(destination,'.reviews');try{await mkdir(dir,{mode:0o700})}catch(error){if(error.code!=='EEXIST')throw error}
      const st=await lstat(dir);if(!st.isDirectory()||st.isSymbolicLink())throw new Error('Unsafe vault review directory');
      for(const review of reviews){
        const reviewText=await readFile(review.path,'utf8');
        if(await createRecord(join(dir,`${review.id}.json`),reviewText))reviewsSynced++;
      }
      const verified=await listReviews(candidate.id,o.vaultRoot);
      if(reviews.some(x=>!verified.some(y=>y.id===x.id)))throw new Error('Review synchronization did not verify');
    }
  }
  return {vault_available:true,synced,already_present:already,reviews_synced:reviewsSynced,remaining:Math.max(0,work.length-batch.length)};
}

export async function recordSharedLearning(candidate,options={}) {
  const o=opts(options);
  if(o.explicit)return recordLearning(candidate,o.vaultRoot);
  if(await vaultAvailable(o.vaultRoot)){
    const sync=await syncLearningOutbox(options);
    return {...await recordLearning(candidate,o.vaultRoot),storage:'memory_vault',sync_pending:false,sync};
  }
  const box=await outboxRoot(o,true);
  return {...await recordLearning(candidate,box),storage:'private_local_outbox',sync_pending:true};
}

export async function getSharedLearning(id,options={}) {
  const o=opts(options);
  if(o.explicit)return getLearning(id,o.vaultRoot);
  const available=await vaultAvailable(o.vaultRoot),box=await outboxRoot(o,false);
  if(available){const record=await existing(o.vaultRoot,id);if(record){const pending=box&&await existing(box,id)?await unsyncedReviewCount(id,box,o.vaultRoot):0;return {...record,storage:'memory_vault',sync_pending:pending>0,pending_reviews:pending}}}
  const record=box&&await existing(box,id);
  if(record)return {...record,storage:'private_local_outbox',sync_pending:true};
  const error=new Error('Learning candidate not found');error.code='ENOENT';throw error;
}

export async function listSharedLearnings(options={},limit=50) {
  const o=opts(options);
  if(o.explicit)return {candidates:await listLearnings(o.vaultRoot,limit),vault_available:true,pending_count:0};
  const available=await vaultAvailable(o.vaultRoot),box=await outboxRoot(o,false);
  const records=available?await listLearnings(o.vaultRoot,1000):[],pending=box?await listLearnings(box,1000):[];
  const map=new Map(records.map(x=>[x.id,{...x,storage:'memory_vault',sync_pending:false}]));
  for(const x of pending){
    if(!map.has(x.id))map.set(x.id,{...x,storage:'private_local_outbox',sync_pending:true});
    else {const count=await unsyncedReviewCount(x.id,box,o.vaultRoot);if(count)map.set(x.id,{...map.get(x.id),sync_pending:true,pending_reviews:count})}
  }
  const all=[...map.values()].sort((a,b)=>b.recorded_at.localeCompare(a.recorded_at));
  return {candidates:all.slice(0,Math.max(1,Math.min(limit,1000))),vault_available:available,pending_count:all.filter(x=>x.sync_pending).length,
    pending_count_basis:available?'records_or_reviews_missing_from_vault':'outbox_records_requiring_vault_comparison',
    pending_count_note:available?'Count reflects records or reviews not present in the available vault.':'The vault is offline: outbox records need comparison, and may already exist in the vault.'};
}

export async function searchSharedLearnings(query,options={},limit=10) {
  const o=opts(options);
  if(o.explicit)return searchLearnings(query,o.vaultRoot,limit);
  const terms=[...new Set((String(query).toLowerCase().match(/[a-z0-9]+/g)||[]).filter(t=>t.length>2))];
  if(!terms.length)return [];
  const {candidates}=await listSharedLearnings(options,1000);
  return candidates.map(record=>({...record,matched_terms:terms.filter(t=>[record.title,record.lesson,record.context,record.outcome,record.project].join(' ').toLowerCase().includes(t))})).filter(x=>x.matched_terms.length).sort((a,b)=>b.matched_terms.length-a.matched_terms.length||b.recorded_at.localeCompare(a.recorded_at)).slice(0,Math.max(1,Math.min(limit,50)));
}

export async function reviewSharedLearning(input,options={}) {
  const o=opts(options),candidate=await getSharedLearning(input.candidate_id,options);
  return reviewLearning(input,o.explicit||candidate.storage==='memory_vault'?o.vaultRoot:rootOf(o));
}

export async function listSharedReviews(id,options={}) {
  const o=opts(options),candidate=await getSharedLearning(id,options);
  if(o.explicit)return listReviews(id,o.vaultRoot);
  const reviews=candidate.storage==='memory_vault'?await listReviews(id,o.vaultRoot):[],box=await outboxRoot(o,false);
  if(box&&await existing(box,id))for(const review of await listReviews(id,box))if(!reviews.some(x=>x.id===review.id))reviews.push(review);
  return reviews.sort((a,b)=>b.reviewed_at.localeCompare(a.reviewed_at));
}
