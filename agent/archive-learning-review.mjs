// Turn one explicitly selected historical excerpt into a reviewable pointer.
// The evidence receipt stores only source identifiers and a hash, not text.
import {createHash} from 'node:crypto';
import {lstat,mkdir,readFile} from 'node:fs/promises';
import {homedir} from 'node:os';
import {join,basename} from 'node:path';
import {createRecord} from './atomic-record.mjs';
import {getArchiveLearning} from './chat-archive.mjs';
import {recordSharedLearning,listSharedLearnings,getSharedLearning} from './learning-access.mjs';

export async function saveArchiveLearning(reference,{agent='Workbench',learningOptions={},evidenceRoot}={}) {
  if(typeof agent!=='string'||!agent.trim()||agent.length>80)throw new Error('Invalid agent');
  const item=await getArchiveLearning(reference);
  if(!['user','assistant'].includes(item.role)||!['desktop','excerpt','export'].includes(item.source)||!['desktop','partial','excerpt','export'].includes(item.coverage))throw new Error('Unsupported source metadata');
  const receipt={format:'chatgpt-archive-learning-reference-v1',conversation_id:item.conversation_id,message_id:item.message_id,
    kind:item.kind,start_offset:item.start_offset,source:item.source,coverage:item.coverage,role:item.role,
    excerpt_sha256:createHash('sha256').update(item.snippet,'utf8').digest('hex')};
  const content=JSON.stringify(receipt,null,2)+'\n',id=createHash('sha256').update(content).digest('hex');
  const parent=join(homedir(),'Library','Application Support','SecondBrainBridge');
  const root=evidenceRoot||join(parent,'archive-learning-evidence');
  if(!evidenceRoot){const p=await lstat(parent);if(!p.isDirectory()||p.isSymbolicLink()||p.uid!==process.getuid()||(p.mode&0o077))throw new Error('Unsafe evidence parent')}
  try{await mkdir(root,{mode:0o700})}catch(error){if(error.code!=='EEXIST')throw error}
  const st=await lstat(root);if(!st.isDirectory()||st.isSymbolicLink()||st.uid!==process.getuid()||(st.mode&0o077))throw new Error('Unsafe evidence directory');
  const path=join(root,id+'.json');
  if(!await createRecord(path,content)){
    const existing=await lstat(path);
    if(!existing.isFile()||existing.isSymbolicLink()||existing.uid!==process.getuid()||(existing.mode&0o077)||existing.size>16384||(await readFile(path,'utf8'))!==content)throw new Error('Evidence receipt mismatch');
  }
  const lesson=`Review the source-linked ${item.kind} excerpt identified by SHA-256 ${receipt.excerpt_sha256}.`;
  const current=await listSharedLearnings(learningOptions,1000);
  const previous=current.candidates.find(x=>x.project==='ChatGPT archive'&&x.lesson===lesson&&x.evidence.includes(path));
  if(previous)return {candidate_id:previous.id,status:'candidate',storage:previous.storage||'explicit_test_root',sync_pending:!!previous.sync_pending,duplicate:true,evidence_path:path,reference:receipt};
  const candidate=await recordSharedLearning({title:`ChatGPT ${item.kind} excerpt for review`,
    lesson,
    context:`Historical ${item.role} message ${item.message_id} in conversation ${item.conversation_id}; source ${item.source}, coverage ${item.coverage}, character offset ${item.start_offset}.`,
    outcome:'Source pointer recorded; excerpt and its context require independent review.',evidence:[path,item.url],agent:agent.trim(),project:'ChatGPT archive'},learningOptions);
  return {candidate_id:candidate.id,status:'candidate',storage:candidate.storage||'explicit_test_root',sync_pending:!!candidate.sync_pending,duplicate:candidate.duplicate,evidence_path:path,reference:receipt};
}

export async function checkArchiveLearningSource(candidateId,{learningOptions={},evidenceRoot}={}) {
  const candidate=await getSharedLearning(candidateId,learningOptions);
  if(candidate.project!=='ChatGPT archive')throw new Error('Not an archive candidate');
  const root=evidenceRoot||join(homedir(),'Library','Application Support','SecondBrainBridge','archive-learning-evidence');
  const st=await lstat(root);if(!st.isDirectory()||st.isSymbolicLink()||st.uid!==process.getuid()||(st.mode&0o077))throw new Error('Unsafe evidence directory');
  const paths=candidate.evidence.filter(p=>typeof p==='string'&&p===join(root,basename(p))&&/^[a-f0-9]{64}\.json$/.test(basename(p)));
  if(paths.length!==1)throw new Error('Archive evidence reference missing');
  const path=paths[0],info=await lstat(path);
  if(!info.isFile()||info.isSymbolicLink()||info.uid!==process.getuid()||(info.mode&0o077)||info.size>16384)throw new Error('Unsafe evidence receipt');
  const raw=await readFile(path,'utf8');
  if(createHash('sha256').update(raw).digest('hex')+'.json'!==basename(path))throw new Error('Evidence receipt mismatch');
  const receipt=JSON.parse(raw);
  if(receipt.format!=='chatgpt-archive-learning-reference-v1'||!/^[a-f0-9]{64}$/.test(receipt.excerpt_sha256||''))throw new Error('Invalid evidence receipt');
  let current;
  try{current=await getArchiveLearning(receipt)}catch{return {candidate_id:candidateId,status:'source_unavailable_or_changed',matches:false,note:'The source reference could not be retrieved; this is not a factual assessment.'}}
  const matches=createHash('sha256').update(current.snippet,'utf8').digest('hex')===receipt.excerpt_sha256&&current.source===receipt.source&&current.coverage===receipt.coverage&&current.role===receipt.role;
  return {candidate_id:candidateId,status:matches?'source_matches':'source_changed',matches,note:'Matching source evidence identifies the excerpt; it does not prove the claim.'};
}
