// Private, append-only copies of validated learning candidates and reviews.
// A remote copy is a backup, not a promotion or proof of a learning's truth.
import {createHash} from 'node:crypto';
import {spawn} from 'node:child_process';
import {lstat, mkdir, mkdtemp, readFile, readdir, realpath, rm} from 'node:fs/promises';
import {homedir} from 'node:os';
import {basename, dirname, join} from 'node:path';
import {defaultLearningRoot,getLearning,parseLearningRecord} from './learning-store.mjs';
import {listReviews,parseReviewRecord} from './learning-review.mjs';
import {createRecord} from './atomic-record.mjs';

const base=join(homedir(),'Library','Application Support','SecondBrainBridge');
const outbox=join(base,'learning-outbox','Shared-Agent-Learnings');
const ackRoot=join(base,'learning-outbox-replica-acks');
const helper='C:\\Users\\Isaia\\AppData\\Local\\SecondBrainOrion\\private\\claude-indexing-20261127\\learning-outbox-55c2fa81-v1.py';
const helperHash='55c2fa813a53ef8579e9ea5fa0b2db139939992910b6e45931deae84b36049ac';
const checker='C:\\orion\\releases\\orion-control-plane-everreach-native-20261127\\workers\\check_private_acl.ps1';
const checkerHash='89d3f3eb1fc188b8f0458abf73a9546ba6451e1e24f9de27f091762a5738ff5a';
const remoteRoot='C:\\Users\\Isaia\\AppData\\Local\\SecondBrainOrion\\private\\learning-outbox-backup';
const python='C:\\Users\\Isaia\\AppData\\Local\\Programs\\Python\\Python311\\python.exe';
const ps=`$ErrorActionPreference='Stop';$h='${helper}';$c='${checker}';if((Get-FileHash -LiteralPath $h -Algorithm SHA256).Hash.ToLower() -ne '${helperHash}'){throw 'helper pin'};if((Get-FileHash -LiteralPath $c -Algorithm SHA256).Hash.ToLower() -ne '${checkerHash}'){throw 'checker pin'};$a=(& $c -Path '${remoteRoot}' -Recurse|ConvertFrom-Json);if(-not $a.private_allowlist_pass){throw 'backup ACL'};$v=[Console]::In.ReadToEnd();$v | & '${python}' $h;exit $LASTEXITCODE`;
const encoded=Buffer.from(ps,'utf16le').toString('base64');
const keyPattern=/^(candidate|review)-([a-f0-9]{24})-([a-f0-9]{64})$/;
const hash=raw=>createHash('sha256').update(raw).digest('hex');

async function privateDir(path,create=false){
  if(create)try{await mkdir(path,{mode:0o700})}catch(e){if(e.code!=='EEXIST')throw e}
  const s=await lstat(path);if(!s.isDirectory()||s.isSymbolicLink()||s.uid!==process.getuid()||(s.mode&0o077))throw new Error('Unsafe backup directory');
}

async function privateBytes(path){
  const a=await lstat(path);if(!a.isFile()||a.isSymbolicLink()||a.uid!==process.getuid()||(a.mode&0o077)||a.size>32768)throw new Error('Unsafe learning backup source');
  const raw=await readFile(path),b=await lstat(path);
  if(a.ino!==b.ino||a.size!==b.size||a.mtimeMs!==b.mtimeMs||raw.length!==a.size)throw new Error('Learning changed while reading');
  return raw;
}

function invoke(request){
  return new Promise((resolve,reject)=>{
    const child=spawn('/usr/bin/ssh',['-o','BatchMode=yes','-o','ConnectTimeout=3','orion','powershell','-NoProfile','-NonInteractive','-EncodedCommand',encoded],{stdio:['pipe','pipe','pipe']});
    let output='',done=false;const finish=(e,v)=>{if(done)return;done=true;clearTimeout(timer);e?reject(e):resolve(v)};
    const timer=setTimeout(()=>{child.kill();finish(new Error('Orion backup timed out'))},15000);
    child.on('error',()=>finish(new Error('Orion unavailable')));
    child.stdout.on('data',c=>{output+=c;if(Buffer.byteLength(output)>250000){child.kill();finish(new Error('Backup response too large'))}});
    child.stderr.on('data',()=>{});child.stdin.on('error',()=>{});
    child.on('close',code=>{if(code!==0)return finish(new Error('Orion backup failed'));try{finish(null,JSON.parse(output))}catch{finish(new Error('Invalid backup response'))}});
    child.stdin.end(JSON.stringify(request));
  });
}

async function inventoryRoot(root){
  const entries=[],names=(await readdir(root)).filter(n=>/^[a-f0-9]{24}\.md$/.test(n)).sort();
  if(names.length>1000)throw new Error('Learning inventory exceeds limit');
  for(const name of names){
    const id=name.slice(0,24),raw=await privateBytes(join(root,name));parseLearningRecord(id,raw.toString('utf8'));
    entries.push({key:`candidate-${id}-${hash(raw)}`,raw});
  }
  const reviews=join(root,'.reviews');let reviewNames=[];
  try{await privateDir(reviews);reviewNames=(await readdir(reviews)).filter(n=>/^[a-f0-9]{24}\.json$/.test(n)).sort()}catch(e){if(e.code!=='ENOENT')throw e}
  if(reviewNames.length>1000)throw new Error('Review inventory exceeds limit');
  for(const name of reviewNames){const raw=await privateBytes(join(reviews,name)),review=parseReviewRecord(raw.toString('utf8'));if(review.id!==name.slice(0,24))throw new Error('Review filename mismatch');entries.push({key:`review-${review.id}-${hash(raw)}`,raw})}
  if(entries.length>2000)throw new Error('Backup inventory exceeds limit');
  return entries;
}

export async function inventorySharedLearningBackups(){
  await privateDir(base);
  let outboxEntries=[],vaultEntries=[],vaultAvailable=false;
  let outboxExists=false;
  try{await privateDir(join(base,'learning-outbox'));await privateDir(outbox);outboxExists=true}catch(e){if(e.code!=='ENOENT')throw e}
  if(outboxExists)outboxEntries=await inventoryRoot(outbox);
  let resolved;
  try{resolved=await realpath(defaultLearningRoot())}catch(e){if(e.code!=='ENOENT')throw e}
  if(resolved){await privateDir(resolved);vaultEntries=await inventoryRoot(resolved);vaultAvailable=true}
  const entries=[...new Map([...outboxEntries,...vaultEntries].map(item=>[item.key,item])).values()];
  if(entries.length>2000)throw new Error('Backup inventory exceeds limit');
  return {entries,vault_available:vaultAvailable,outbox_records:outboxEntries.length,vault_records:vaultEntries.length};
}

export async function replicateOutbox(limit=10){
  if(!Number.isSafeInteger(limit)||limit<1||limit>20)throw new Error('Invalid backup limit');
  const inventory=await inventorySharedLearningBackups(),entries=inventory.entries;await privateDir(ackRoot,true);
  const names=new Set(await readdir(ackRoot));let copied=0,pending=0;
  for(const item of entries){
    if(names.has(item.key)){
      const raw=await privateBytes(join(ackRoot,item.key));
      if(raw.toString()!==item.key+'\n')throw new Error('Invalid backup acknowledgement');
      continue;
    }
    if(copied>=limit){pending++;continue}
    const result=await invoke({action:'put',key:item.key,data:item.raw.toString('base64')});
    if(result.key!==item.key||result.verified!==true||result.bytes!==item.raw.length)throw new Error('Invalid backup verification');
    const ack=Buffer.from(item.key+'\n');await createRecord(join(ackRoot,item.key),ack);
    if(!(await privateBytes(join(ackRoot,item.key))).equals(ack))throw new Error('Invalid backup acknowledgement');
    copied++;
  }
  return {total:entries.length,copied,pending,vault_available:inventory.vault_available,outbox_records:inventory.outbox_records,vault_records:inventory.vault_records};
}

export async function verifyOutboxReplica(key){
  if(!keyPattern.test(key))throw new Error('Invalid backup key');
  const result=await invoke({action:'verify',key});
  if(result.key!==key||result.verified!==true||!Number.isSafeInteger(result.bytes)||result.bytes<1||result.bytes>32768)throw new Error('Invalid backup verification');
  return {key,verified:true,bytes:result.bytes};
}

export async function listOutboxReplicas(){
  const result=await invoke({action:'list'});
  if(!Array.isArray(result.keys)||result.keys.length>2000||result.keys.some(x=>typeof x!=='string'||!keyPattern.test(x)))throw new Error('Invalid backup inventory');
  return result.keys;
}

// Restore only to the existing private outbox. Validate the retrieved bytes in
// a separate private temporary root before any no-overwrite publication.
export async function restoreOutboxReplica(key,{destinationRoot=outbox}={}){
  const match=typeof key==='string'&&key.match(keyPattern);if(!match)throw new Error('Invalid backup key');
  const result=await invoke({action:'get',key});
  if(result.key!==key||result.verified!==true||!Number.isSafeInteger(result.bytes)||result.bytes<1||result.bytes>32768||typeof result.data!=='string'||result.data.length>45000)throw new Error('Invalid backup response');
  const raw=Buffer.from(result.data,'base64');
  if(raw.length!==result.bytes||hash(raw)!==match[3])throw new Error('Backup content mismatch');
  await privateDir(base);
  if(basename(destinationRoot)!=='Shared-Agent-Learnings')throw new Error('Invalid restore destination');
  await privateDir(dirname(destinationRoot),destinationRoot===outbox);await privateDir(destinationRoot,true);
  const temp=await mkdtemp(join(base,'.learning-restore-'));
  try{
    const verifyRoot=join(temp,'Shared-Agent-Learnings');await privateDir(temp);await privateDir(verifyRoot,true);
    let destination;
    if(match[1]==='candidate'){
      await createRecord(join(verifyRoot,match[2]+'.md'),raw);await getLearning(match[2],verifyRoot);
      destination=join(destinationRoot,match[2]+'.md');
    }else{
      let record;try{record=JSON.parse(raw.toString('utf8'))}catch{throw new Error('Malformed review backup')}
      if(!/^[a-f0-9]{24}$/.test(record.candidate_id||''))throw new Error('Invalid review candidate');
      const candidate=await getLearning(record.candidate_id,destinationRoot);
      await createRecord(join(verifyRoot,record.candidate_id+'.md'),await privateBytes(candidate.path));
      const reviews=join(verifyRoot,'.reviews');await privateDir(reviews,true);
      await createRecord(join(reviews,match[2]+'.json'),raw);
      if(!(await listReviews(record.candidate_id,verifyRoot)).some(x=>x.id===match[2]))throw new Error('Review backup validation failed');
      const targetReviews=join(destinationRoot,'.reviews');await privateDir(targetReviews,true);
      destination=join(targetReviews,match[2]+'.json');
    }
    const created=await createRecord(destination,raw);
    if(!(await privateBytes(destination)).equals(raw))throw new Error('Existing outbox record differs');
    return {key,restored:created,verified:true};
  }finally{await rm(temp,{recursive:true,force:true})}
}
