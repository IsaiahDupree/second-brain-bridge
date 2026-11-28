// Read only the latest owner-private, on-demand retrieval diagnostic.
import {lstat,readdir,readFile} from 'node:fs/promises';
import {homedir} from 'node:os';
import {join} from 'node:path';

export async function latestRetrievalDiagnostic(){
  const root=join(homedir(),'Library','Application Support','SecondBrainBridge','retrieval-evaluations');
  let dir;try{dir=await lstat(root)}catch(e){if(e.code==='ENOENT')return null;throw e}
  if(!dir.isDirectory()||dir.isSymbolicLink()||dir.uid!==process.getuid()||(dir.mode&0o077))throw Error('Unsafe diagnostic directory');
  const names=(await readdir(root)).filter(x=>/^report-\d{13}-[a-f0-9]{8}\.json$/.test(x)).sort();
  if(names.length>1000)throw Error('Diagnostic inventory exceeds limit');
  if(!names.length)return null;
  const path=join(root,names.at(-1)),s=await lstat(path);
  if(!s.isFile()||s.isSymbolicLink()||s.uid!==process.getuid()||(s.mode&0o077)||s.size>65536)throw Error('Unsafe diagnostic report');
  const r=JSON.parse(await readFile(path,'utf8'));
  if(r.format!=='second-brain-retrieval-diagnostic-v1'||!Number.isFinite(Date.parse(r.observed_at))||!Array.isArray(r.observations)||r.observations.length>20||!r.aggregate||r.case_count!==r.observations.length)throw Error('Invalid diagnostic report');
  for(const name of ['recall_at_1','recall_at_5','recall_at_10','reciprocal_rank','unanswerable_correct']){const m=r.aggregate[name];if(!m||!Number.isSafeInteger(m.n)||m.n<0||m.n>20||!(m.value===null||(Number.isFinite(m.value)&&m.value>=0&&m.value<=1)))throw Error('Invalid metric')}
  const observations=r.observations.map(x=>{const rank=x.metrics?.first_relevant_rank??null;if(typeof x.id!=='string'||!/^[a-z0-9-]{1,80}$/.test(x.id)||!['research','agent-memory','orion-repositories'].includes(x.source)||!['scored','gold_unavailable','search_failed','source_unavailable'].includes(x.status)||!(rank===null||(Number.isSafeInteger(rank)&&rank>=1&&rank<=10)))throw Error('Invalid observation');return {id:x.id,source:x.source,status:x.status,first_relevant_rank:rank}});
  return {observed_at:r.observed_at,case_count:r.case_count,aggregate:r.aggregate,observations,scope:r.scope,warning:r.warning};
}
