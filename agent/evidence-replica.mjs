// Replicate bounded source-identity receipts to the private Orion store.
// A local acknowledgement records a past successful remote hash check, not an
// ongoing guarantee of availability. Explicit verification rechecks Orion.
import {createHash} from 'node:crypto';
import {spawn} from 'node:child_process';
import {lstat,mkdir,readFile,readdir} from 'node:fs/promises';
import {homedir} from 'node:os';
import {basename,dirname,join} from 'node:path';
import {createRecord} from './atomic-record.mjs';
import {getSharedLearning} from './learning-access.mjs';

const base=join(homedir(),'Library','Application Support','SecondBrainBridge');
const root=join(base,'archive-learning-evidence'),acks=join(base,'archive-learning-replica-acks');
const idPattern=/^[a-f0-9]{64}$/;
const helper='C:\\Users\\Isaia\\AppData\\Local\\SecondBrainOrion\\private\\claude-indexing-20261127\\learning-evidence-72a1c5f2-v1.py';
const helperHash='72a1c5f2c0cedde6cbef63f44bfd709da628b93d545ed5708bc221c7014b94e2';
const checker='C:\\orion\\releases\\orion-control-plane-everreach-native-20261127\\workers\\check_private_acl.ps1';
const checkerHash='89d3f3eb1fc188b8f0458abf73a9546ba6451e1e24f9de27f091762a5738ff5a';
const remoteRoot='C:\\Users\\Isaia\\AppData\\Local\\SecondBrainOrion\\private\\learning-evidence';
const python='C:\\Users\\Isaia\\AppData\\Local\\Programs\\Python\\Python311\\python.exe';
const ps=`$ErrorActionPreference='Stop';$h='${helper}';$c='${checker}';if((Get-FileHash -LiteralPath $h -Algorithm SHA256).Hash.ToLower() -ne '${helperHash}'){throw 'helper pin'};if((Get-FileHash -LiteralPath $c -Algorithm SHA256).Hash.ToLower() -ne '${checkerHash}'){throw 'checker pin'};$a=(& $c -Path '${remoteRoot}' -Recurse|ConvertFrom-Json);if(-not $a.private_allowlist_pass){throw 'replica ACL'};$v=[Console]::In.ReadToEnd();$v | & '${python}' $h;exit $LASTEXITCODE`;
const encoded=Buffer.from(ps,'utf16le').toString('base64');

async function privateDirectory(path,create=false) {
  if(create){try{await mkdir(path,{mode:0o700})}catch(error){if(error.code!=='EEXIST')throw error}}
  const x=await lstat(path);if(!x.isDirectory()||x.isSymbolicLink()||x.uid!==process.getuid()||(x.mode&0o077))throw new Error('Unsafe evidence directory');
}

async function localReceipt(id,directory=root) {
  if(!idPattern.test(id))throw new Error('Invalid evidence id');
  await privateDirectory(base);await privateDirectory(directory);
  const path=join(directory,id+'.json'),info=await lstat(path);
  if(!info.isFile()||info.isSymbolicLink()||info.uid!==process.getuid()||(info.mode&0o077)||info.size>16384)throw new Error('Unsafe evidence receipt');
  const raw=await readFile(path);if(createHash('sha256').update(raw).digest('hex')!==id)throw new Error('Evidence receipt hash mismatch');
  return raw;
}

function invoke(request) {
  return new Promise((resolve,reject)=>{
    const child=spawn('/usr/bin/ssh',['-o','BatchMode=yes','-o','ConnectTimeout=3','orion','powershell','-NoProfile','-NonInteractive','-EncodedCommand',encoded],{stdio:['pipe','pipe','pipe']});
    let output='',finished=false;
    const finish=(error,value)=>{if(finished)return;finished=true;clearTimeout(timer);error?reject(error):resolve(value)};
    const timer=setTimeout(()=>{child.kill();finish(new Error('Orion evidence operation timed out'))},15000);
    child.on('error',()=>finish(new Error('Orion connection unavailable')));
    child.stdout.on('data',chunk=>{output+=chunk;if(Buffer.byteLength(output)>32768){child.kill();finish(new Error('Orion response exceeded limit'))}});
    child.stderr.on('data',()=>{});child.stdin.on('error',()=>{});
    child.on('close',code=>{if(code!==0)return finish(new Error('Orion evidence operation failed'));try{finish(null,JSON.parse(output))}catch{finish(new Error('Invalid Orion response'))}});
    child.stdin.end(JSON.stringify(request));
  });
}

function validateReply(data,id) {
  if(!data||data.id!==id||data.verified!==true||!Number.isSafeInteger(data.bytes)||data.bytes<1||data.bytes>16384)throw new Error('Invalid Orion evidence response');
}

export async function replicateEvidence(id) {
  const raw=await localReceipt(id),result=await invoke({action:'put',id,data:raw.toString('base64')});
  validateReply(result,id);if(result.bytes!==raw.length)throw new Error('Orion evidence size mismatch');
  await privateDirectory(acks,true);
  const record=JSON.stringify({id,verified:true,transport:'authenticated_orion_ssh'})+'\n';
  const path=join(acks,id+'.json');
  if(!await createRecord(path,record)){
    const i=await lstat(path);if(!i.isFile()||i.isSymbolicLink()||i.uid!==process.getuid()||(i.mode&0o077)||i.size>1024||(await readFile(path,'utf8'))!==record)throw new Error('Invalid replication acknowledgement');
  }
  return {id,replicated:true,created:result.created===true};
}

export async function pendingEvidence() {
  await privateDirectory(base);
  try{await privateDirectory(root)}catch(error){if(error.code==='ENOENT')return {total:0,pending:0,ids:[]};throw error}
  await privateDirectory(acks,true);
  const names=(await readdir(root)).filter(x=>/^[a-f0-9]{64}\.json$/.test(x)).sort();
  if(names.length>1000)throw new Error('Evidence inventory exceeds limit');
  const pending=[];
  for(const name of names){
    const id=name.slice(0,64),path=join(acks,name);
    try{const i=await lstat(path);if(!i.isFile()||i.isSymbolicLink()||i.uid!==process.getuid()||(i.mode&0o077)||i.size>1024)throw new Error('Unsafe acknowledgement');const a=JSON.parse(await readFile(path,'utf8'));if(a.id!==id||a.verified!==true||a.transport!=='authenticated_orion_ssh')throw new Error('Invalid acknowledgement')}
    catch(error){if(error.code==='ENOENT')pending.push(id);else throw error}
  }
  return {total:names.length,pending:pending.length,ids:pending};
}

export async function replicatePendingEvidence(limit=10) {
  if(!Number.isSafeInteger(limit)||limit<1||limit>20)throw new Error('Invalid replication limit');
  const before=await pendingEvidence();let replicated=0;
  for(const id of before.ids.slice(0,limit)){await replicateEvidence(id);replicated++}
  return {total:before.total,replicated,pending:Math.max(0,before.pending-replicated)};
}

async function candidateReceiptId(candidateId,options={}) {
  const candidate=await getSharedLearning(candidateId,options);
  if(candidate.project!=='ChatGPT archive')throw new Error('Not an archive candidate');
  const paths=candidate.evidence.filter(p=>typeof p==='string'&&p===join(root,basename(p))&&/^[a-f0-9]{64}\.json$/.test(basename(p)));
  if(paths.length!==1)throw new Error('Archive evidence reference missing');
  return basename(paths[0]).slice(0,64);
}

export async function verifyEvidenceReplica(candidateId,options={}) {
  const id=await candidateReceiptId(candidateId,options),data=await invoke({action:'verify',id});validateReply(data,id);
  return {candidate_id:candidateId,replica_verified:true,bytes:data.bytes,note:'Remote receipt integrity checked; the source claim remains unverified.'};
}

export async function repairEvidenceReplica(candidateId,options={}) {
  const id=await candidateReceiptId(candidateId,options),result=await replicateEvidence(id);
  return {candidate_id:candidateId,replicated:result.replicated,created:result.created};
}

export async function restoreEvidenceInto(id,destination=root) {
  if(!idPattern.test(id))throw new Error('Invalid evidence id');
  const data=await invoke({action:'get',id});validateReply(data,id);
  if(typeof data.data!=='string'||data.data.length>32768)throw new Error('Invalid replica content');
  const raw=Buffer.from(data.data,'base64');if(raw.length!==data.bytes||createHash('sha256').update(raw).digest('hex')!==id)throw new Error('Replica integrity mismatch');
  await privateDirectory(dirname(destination));await privateDirectory(destination,true);
  const path=join(destination,id+'.json'),created=await createRecord(path,raw);
  const check=await localReceipt(id,destination);if(!check.equals(raw))throw new Error('Existing receipt differs');
  return {restored:created,verified:true};
}

export async function restoreEvidenceReplica(candidateId,options={}) {
  const id=await candidateReceiptId(candidateId,options),result=await restoreEvidenceInto(id);
  return {candidate_id:candidateId,...result};
}
