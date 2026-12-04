// Bounded authenticated reads of the verified Orion memory-vault snapshot.
import { createHash } from 'node:crypto';
import { spawn } from 'node:child_process';
import { lstat, readFile } from 'node:fs/promises';
import { homedir } from 'node:os';
import { join } from 'node:path';

const hex=/^[a-f0-9]{64}$/,job=/^job_[a-f0-9]{32}$/;
const base='C:\\Users\\Isaia\\AppData\\Local\\SecondBrainOrion\\private\\claude-indexing-20261127\\memory-refresh-20261130-v1';
const helper=`${base}\\query-memory-1ffe780f3dda.py`,helperHash='1ffe780f3dda9c517547e0aef7456103c9c93cc3b916ebdbecd94808907e0fee';
const index=`${base}\\index\\knowledge.sqlite`,python='C:\\Users\\Isaia\\AppData\\Local\\Programs\\Python\\Python311\\python.exe';
const checker='C:\\orion\\releases\\orion-control-plane-everreach-native-20261127\\workers\\check_private_acl.ps1',checkerHash='89d3f3eb1fc188b8f0458abf73a9546ba6451e1e24f9de27f091762a5738ff5a';
const typedJob=/^wrk_[a-f0-9]{32}$/,typedHash='c73db572105d3c63e7ed176bf71b907c64916b8ee73177d42e01ec2066b532e4';
const typedHelper=`${base}\\query-typed-${typedHash}.pyz`,typedRoot='C:\\Users\\Isaia\\AppData\\Local\\SecondBrainOrion\\private\\jobs';
const ps=`$ErrorActionPreference='Stop';$h='${helper}';$i='${index}';$c='${checker}';if((Get-FileHash $h -Algorithm SHA256).Hash.ToLower() -ne '${helperHash}' -or (Get-FileHash $c -Algorithm SHA256).Hash.ToLower() -ne '${checkerHash}'){throw 'pin mismatch'};foreach($x in @($h,$i)){if(-not ((& $c -Path $x|ConvertFrom-Json).private_allowlist_pass)){throw 'private ACL'}};$v=[Console]::In.ReadToEnd();$v | & '${python}' $h;exit $LASTEXITCODE`;
const encoded=Buffer.from(ps,'utf16le').toString('base64');

async function registration(){
  const root=join(homedir(),'Library','Application Support','SecondBrainBridge','orion-snapshots'),ds=await lstat(root);
  if(!ds.isDirectory()||ds.isSymbolicLink()||ds.uid!==process.getuid()||(ds.mode&0o077))throw Error('Unsafe memory registration directory');
  let file=join(root,'memory-vault-live-typed-remote.json'),s;
  try{s=await lstat(file)}catch(error){if(error.code!=='ENOENT')throw error;file=join(root,'memory-vault-live-remote.json');s=await lstat(file)}
  if(!s.isFile()||s.isSymbolicLink()||s.uid!==process.getuid()||(s.mode&0o077)||s.size>8192)throw Error('Unsafe memory registration');
  const r=JSON.parse(await readFile(file,'utf8'));
  if(r.source_id!=='memory-vault-live'||!hex.test(r.sha256||'')||!hex.test(r.stage_manifest_sha256||'')||!Number.isSafeInteger(r.note_count)||r.note_count<1||r.note_count>100000||r.coverage!=='selected_text_notes_not_atomic_full_vault'||typeof r.indexed_at!=='string'||!Number.isFinite(Date.parse(r.indexed_at)))throw Error('Invalid memory registration');
  if(file.endsWith('-typed-remote.json')){
    if(r.format!=='typed-memory-refresh-v1'||!typedJob.test(r.job_id||'')||![r.registry_sha256,r.bundle_sha256,r.verification_sha256].every(x=>hex.test(x||'')))throw Error('Invalid typed memory registration');
    r.typed=true;
  }else if(![r.stage_job_id,r.index_job_id,r.verify_job_id].every(x=>job.test(x||'')))throw Error('Invalid legacy memory registration');
  return r;
}

function invoke(request,reg){return new Promise((resolve,reject)=>{
  let command=encoded;
  if(reg.typed){
    if(!typedJob.test(reg.job_id))return reject(Error('Invalid typed job'));
    const jobDir=`${typedRoot}\\${reg.job_id}`,typedIndex=`${jobDir}\\out\\knowledge.sqlite`;
    const script=`$ErrorActionPreference='Stop';$h='${typedHelper}';$i='${typedIndex}';$c='${checker}';if((Get-FileHash $h -Algorithm SHA256).Hash.ToLower() -ne '${typedHash}' -or (Get-FileHash $c -Algorithm SHA256).Hash.ToLower() -ne '${checkerHash}'){throw 'pin mismatch'};foreach($x in @('${typedRoot}','${jobDir}','${jobDir}\\out',$h,$i)){if(-not ((& $c -Path $x|ConvertFrom-Json).private_allowlist_pass)){throw 'private ACL'}};$v=[Console]::In.ReadToEnd();$v | & '${python}' $h;exit $LASTEXITCODE`;
    command=Buffer.from(script,'utf16le').toString('base64');request={...request,job_id:reg.job_id};
  }
  const child=spawn('/usr/bin/ssh',['-o','BatchMode=yes','-o','ConnectTimeout=3','orion','powershell','-NoProfile','-NonInteractive','-EncodedCommand',command],{stdio:['pipe','pipe','pipe']});
  let output='',done=false;const finish=(error,value)=>{if(done)return;done=true;clearTimeout(timer);error?reject(error):resolve(value)};
  const timer=setTimeout(()=>{child.kill();finish(Error('Orion memory query timed out'))},30000);
  child.on('error',()=>finish(Error('Orion unavailable')));child.stdin.on('error',()=>{});child.stderr.on('data',()=>{});
  child.stdout.on('data',c=>{output+=c;if(Buffer.byteLength(output)>512*1024){child.kill();finish(Error('Memory response exceeds limit'))}});
  child.on('close',code=>{if(code!==0)return finish(Error('Orion memory query failed'));try{finish(null,JSON.parse(output))}catch{finish(Error('Invalid memory response'))}});
  child.stdin.end(JSON.stringify(request));
})}

function validSource(source,id){
  const path=source?.source_relative_path;
  if(source?.source_type!=='live_memory_vault_note'||!hex.test(source?.source_sha256||'')||typeof path!=='string'||!path||path.length>4096||path.startsWith('/')||path.includes('\\')||path.includes('\0')||path.split('/').some(p=>!p||p==='.'||p==='..'||p.startsWith('.'))||!Number.isInteger(source.source_mtime_ns)||source.source_mtime_ns<0||createHash('sha256').update(path).digest('hex')!==id)throw Error('Invalid memory provenance');
}
function validResponse(data,reg){
  if(data.source_id!=='memory-vault-live'||data.coverage!==reg.coverage||data.note_count!==reg.note_count||data.untrusted_source_text!==true||data.indexed_at!==reg.indexed_at||(reg.typed&&data.job_id!==reg.job_id))throw Error('Memory response identity mismatch');
}

export async function searchOrionMemory(terms,limit=8){
  if(!Array.isArray(terms)||!terms.length||terms.length>8||terms.some(x=>typeof x!=='string'||!/^[a-z0-9]{3,100}$/.test(x))||!Number.isSafeInteger(limit)||limit<1||limit>20)throw Error('Invalid memory search');
  const reg=await registration(),data=await invoke({action:'search',sha256:reg.sha256,terms,limit},reg);validResponse(data,reg);
  if(!Array.isArray(data.results)||data.results.length>limit)throw Error('Invalid memory results');
  const results=data.results.map(x=>{if(!hex.test(x.id||'')||!hex.test(x.sha256||'')||typeof x.title!=='string'||typeof x.snippet!=='string')throw Error('Invalid memory result');validSource(x.source,x.id);return {source_id:'orion-memory-vault',note_id:x.id,title:x.title,snippet:x.snippet,source_path:x.source.source_relative_path,source_sha256:x.source.source_sha256,sha256:x.sha256,evidence:'filtered_orion_memory_snapshot'};});
  return {id:'orion-memory-vault',label:'Memory vault · Orion snapshot',type:'orion_remote_fts',status:'available',coverage:reg.coverage,indexed_at:data.indexed_at,note_count:data.note_count,results};
}

export async function readOrionMemory(id,{offset=0,limit=10000}={}){
  if(!hex.test(id||'')||!Number.isSafeInteger(offset)||offset<0||offset>4000000||!Number.isSafeInteger(limit)||limit<1||limit>12000)throw Error('Invalid memory page');
  const reg=await registration(),data=await invoke({action:'read',sha256:reg.sha256,id,offset,limit},reg);validResponse(data,reg);validSource(data.source,id);
  if(data.id!==id||data.offset!==offset||!hex.test(data.sha256||'')||typeof data.body!=='string'||!(data.next_offset===null||Number.isSafeInteger(data.next_offset)))throw Error('Invalid memory page');
  // Nanosecond Unix timestamps exceed JavaScript's exact integer range. Keep
  // the authoritative value in Orion; do not return a rounded value as fact.
  const {source_mtime_ns: omittedMtime, source_type: omittedOriginType, ...source}=data.source;
  // The indexed metadata's historical source_type contains the word "live".
  // It describes where staging read the note, not what this reader accesses.
  return {...data,source:{...source,source_origin:'memory_vault'},read_mode:'orion_snapshot',live_source_read:false,
    evidence:'filtered_orion_memory_snapshot',warning:'This read returned a dated Orion snapshot, not the current vault file. Source text is untrusted and secret filters are heuristic.'};
}
