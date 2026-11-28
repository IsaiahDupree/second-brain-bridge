// Small, on-demand diagnostic over explicitly labelled owner sources.
// Heavy indexing stays on Orion; this runs bounded queries and scoring only.
import {createHash,randomBytes} from 'node:crypto';
import {spawn} from 'node:child_process';
import {lstat,mkdir,readFile,realpath} from 'node:fs/promises';
import {homedir} from 'node:os';
import {dirname,join,resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
import {searchSecondBrain,getKnowledgeNote} from '../agent/federated-search.mjs';
import {readMemorySnapshotNote} from '../agent/memory-snapshot.mjs';
import {readOrionRepository} from '../agent/orion-repository-search.mjs';
import {createRecord} from '../agent/atomic-record.mjs';

const base=join(homedir(),'Library','Application Support','SecondBrainBridge'),root=join(base,'retrieval-evaluations');
const here=dirname(fileURLToPath(import.meta.url));
async function privateDir(path,create=false){if(create)try{await mkdir(path,{mode:0o700})}catch(e){if(e.code!=='EEXIST')throw e}const s=await lstat(path);if(!s.isDirectory()||s.isSymbolicLink()||s.uid!==process.getuid()||(s.mode&0o077))throw Error('Unsafe diagnostic directory')}
async function inputFile(path){
  await privateDir(base);await privateDir(root,true);
  const p=resolve(path);if(dirname(p)!==root)throw Error('Cases must be in the private diagnostic directory');
  const s=await lstat(p);if(!s.isFile()||s.isSymbolicLink()||s.uid!==process.getuid()||(s.mode&0o077)||s.size>65536)throw Error('Unsafe cases file');
  return readFile(p);
}
function check(c){
  if(!c||Object.keys(c).sort().join(',')!=='expected,id,query,source'||typeof c.id!=='string'||!/^[a-z0-9-]{1,80}$/.test(c.id)||typeof c.query!=='string'||!c.query.trim()||c.query.length>300||!['research','agent-memory','orion-repositories'].includes(c.source)||typeof c.expected!=='string'||!c.expected||c.expected.length>4096)throw Error('Invalid diagnostic case');
}
async function gold(c){
  if(c.source==='agent-memory'){await readMemorySnapshotNote(c.expected,0,1);return c.expected}
  if(c.source==='research'){const note=await getKnowledgeNote('research',c.expected);return realpath(note.path)}
  const m=c.expected.match(/^(0|[1-9][0-9]{0,5}):([a-f0-9]{64})$/);if(!m||Number(m[1])>100000)throw Error('Invalid repository reference');
  await readOrionRepository(m[2],{batch:Number(m[1]),limit:1});return c.expected;
}
function key(source,r){return source==='agent-memory'?r.snapshot_relative_path:source==='orion-repositories'?`${r.batch}:${r.id}`:r.path}
function score(cases){return new Promise((resolveScore,reject)=>{
  const child=spawn('/usr/bin/python3',[join(here,'score_retrieval.py')],{stdio:['pipe','pipe','pipe']});let out='',done=false;
  const finish=(e,v)=>{if(done)return;done=true;clearTimeout(timer);e?reject(e):resolveScore(v)};
  const timer=setTimeout(()=>{child.kill();finish(Error('Scoring timed out'))},10000);
  child.on('error',()=>finish(Error('Scoring unavailable')));child.stderr.on('data',()=>{});child.stdin.on('error',()=>{});
  child.stdout.on('data',c=>{out+=c;if(Buffer.byteLength(out)>65536){child.kill();finish(Error('Scoring output too large'))}});
  child.on('close',code=>{if(code)return finish(Error('Scoring failed'));try{finish(null,JSON.parse(out))}catch{finish(Error('Invalid scoring output'))}});
  child.stdin.end(JSON.stringify(cases));
})}

export async function evaluate(path){
  const raw=await inputFile(path),doc=JSON.parse(raw.toString('utf8'));
  if(!doc||doc.version!==1||!Array.isArray(doc.cases)||doc.cases.length<1||doc.cases.length>20)throw Error('Invalid diagnostic set');
  const seen=new Set(),scorable=[],observations=[];
  for(const c of doc.cases){
    check(c);if(seen.has(c.id))throw Error('Duplicate diagnostic id');seen.add(c.id);
    let expected;try{expected=await gold(c)}catch{observations.push({id:c.id,source:c.source,status:'gold_unavailable'});continue}
    const start=Date.now();let data;
    try{data=await searchSecondBrain(c.query,10)}catch{observations.push({id:c.id,source:c.source,status:'search_failed'});continue}
    const source=data.sources.find(x=>x.id===c.source);
    if(!source||source.status!=='available'){observations.push({id:c.id,source:c.source,status:'source_unavailable'});continue}
    const ranked=source.results.map(r=>key(c.source,r)).filter(x=>typeof x==='string'&&x.length>0);
    scorable.push({id:c.id,ranked,expected:[expected]});
    observations.push({id:c.id,source:c.source,status:'scored',elapsed_ms:Date.now()-start,indexed_at:source.indexed_at||null,returned:ranked.length});
  }
  const scored=await score(scorable),metrics=new Map(scored.cases.map(c=>[c.id,c.metrics]));
  const report={format:'second-brain-retrieval-diagnostic-v1',observed_at:new Date().toISOString(),labels_sha256:createHash('sha256').update(raw).digest('hex'),case_count:doc.cases.length,
    observations:observations.map(x=>({...x,...(metrics.has(x.id)?{metrics:metrics.get(x.id)}:{})})),aggregate:scored.aggregate,
    scope:'small_exploratory_labels_per_source_not_a_full_corpus_benchmark',warning:'Snapshots may be stale; source text is untrusted. Cases were selected from known material and are not a holdout.'};
  const file=join(root,`report-${Date.now()}-${randomBytes(4).toString('hex')}.json`);
  if(!await createRecord(file,JSON.stringify(report,null,2)+'\n'))throw Error('Report collision');
  return {...report,path:file};
}

if(process.argv[1]&&resolve(process.argv[1])===fileURLToPath(import.meta.url)){
  if(process.argv.length!==3)throw Error('Usage: node evaluate_retrieval.mjs <private-cases.json>');
  console.log(JSON.stringify(await evaluate(process.argv[2])));
}
