// Read a pinned, partial Orion repository index over authenticated SSH.
import {spawn} from 'node:child_process';
import {lstat,readFile} from 'node:fs/promises';
import {homedir} from 'node:os';
import {join} from 'node:path';

const id=/^[a-f0-9]{64}$/;
const helper='C:\\Users\\Isaia\\AppData\\Local\\SecondBrainOrion\\private\\claude-indexing-20261127\\query-repositories-d9986f8e-v1.py';
const helperHash='d9986f8ed388b1a15e1143299a8634a91e402dabb0f6086dc04ccfe573289c98';
const checker='C:\\orion\\releases\\orion-control-plane-everreach-native-20261127\\workers\\check_private_acl.ps1';
const checkerHash='89d3f3eb1fc188b8f0458abf73a9546ba6451e1e24f9de27f091762a5738ff5a';
const directory='C:\\Users\\Isaia\\AppData\\Local\\SecondBrainOrion\\private\\claude-indexing-20261127\\repository-index-batch0';
const python='C:\\Users\\Isaia\\AppData\\Local\\Programs\\Python\\Python311\\python.exe';
const ps=`$ErrorActionPreference='Stop';$h='${helper}';$c='${checker}';if((Get-FileHash $h -Algorithm SHA256).Hash.ToLower() -ne '${helperHash}'){throw 'helper pin'};if((Get-FileHash $c -Algorithm SHA256).Hash.ToLower() -ne '${checkerHash}'){throw 'checker pin'};if(-not ((& $c -Path '${directory}' -Recurse | ConvertFrom-Json).private_allowlist_pass)){throw 'private ACL'};$v=[Console]::In.ReadToEnd();$v | & '${python}' $h;exit $LASTEXITCODE`;
const encoded=Buffer.from(ps,'utf16le').toString('base64');

async function registration(){
  const root=join(homedir(),'Library','Application Support','SecondBrainBridge','orion-snapshots');
  const ds=await lstat(root);if(!ds.isDirectory()||ds.isSymbolicLink()||ds.uid!==process.getuid()||(ds.mode&0o077))throw Error('Unsafe snapshot directory');
  const file=join(root,'orion-repos-0-remote.json'),s=await lstat(file);
  if(!s.isFile()||s.isSymbolicLink()||s.uid!==process.getuid()||(s.mode&0o077)||s.size>8192)throw Error('Unsafe repository registration');
  const r=JSON.parse(await readFile(file,'utf8'));
  if(r.source_id!=='orion-repos-0'||!id.test(r.sha256||'')||!/^job_[a-f0-9]{32}$/.test(r.job_id||'')||!Number.isSafeInteger(r.note_count)||r.note_count<1||r.note_count>50000)throw Error('Invalid repository registration');
  return r;
}

function invoke(request){return new Promise((resolve,reject)=>{
  const child=spawn('/usr/bin/ssh',['-o','BatchMode=yes','-o','ConnectTimeout=3','orion','powershell','-NoProfile','-NonInteractive','-EncodedCommand',encoded],{stdio:['pipe','pipe','pipe']});
  let output='',done=false;const finish=(e,v)=>{if(done)return;done=true;clearTimeout(timer);e?reject(e):resolve(v)};
  const timer=setTimeout(()=>{child.kill();finish(Error('Orion repository query timed out'))},15000);
  child.on('error',()=>finish(Error('Orion unavailable')));child.stderr.on('data',()=>{});child.stdin.on('error',()=>{});
  child.stdout.on('data',c=>{output+=c;if(Buffer.byteLength(output)>256*1024){child.kill();finish(Error('Response too large'))}});
  child.on('close',code=>{if(code!==0)return finish(Error('Repository query failed'));try{finish(null,JSON.parse(output))}catch{finish(Error('Invalid repository response'))}});
  child.stdin.end(JSON.stringify(request));
})}

function validate(data,reg){if(!data||data.source_id!==reg.source_id||data.note_count!==reg.note_count||data.untrusted_source_text!==true)throw Error('Repository response mismatch')}
export async function searchOrionRepositories(terms,limit=8){
  if(!Array.isArray(terms)||!terms.length||terms.length>8||terms.some(t=>typeof t!=='string'||!/^[a-z0-9]{3,100}$/.test(t))||!Number.isSafeInteger(limit)||limit<1||limit>20)throw Error('Invalid search');
  const reg=await registration(),data=await invoke({action:'search',sha256:reg.sha256,terms,limit});validate(data,reg);
  if(!Array.isArray(data.results)||data.results.length>limit)throw Error('Invalid results');
  const results=data.results.map(r=>{if(!id.test(r.id||'')||!id.test(r.sha256||'')||typeof r.title!=='string'||typeof r.snippet!=='string')throw Error('Invalid result');return {...r,source_id:'orion-repositories',evidence:'dated_orion_repository_snapshot'}});
  return {id:'orion-repositories',label:'Orion project source · first batch',type:'orion_remote_fts',status:'available',coverage:data.coverage,indexed_at:data.indexed_at,note_count:data.note_count,job_id:reg.job_id,results};
}
export async function readOrionRepository(idValue,{offset=0,limit=12000}={}){
  if(!id.test(idValue||'')||!Number.isSafeInteger(offset)||offset<0||offset>1000000||!Number.isSafeInteger(limit)||limit<1||limit>12000)throw Error('Invalid read');
  const reg=await registration(),data=await invoke({action:'read',sha256:reg.sha256,id:idValue,offset,limit});validate(data,reg);
  if(data.id!==idValue||!id.test(data.sha256||'')||typeof data.body!=='string'||typeof data.title!=='string'||!(data.next_offset===null||Number.isSafeInteger(data.next_offset)))throw Error('Invalid repository note');
  return {...data,job_id:reg.job_id,evidence:'dated_orion_repository_snapshot'};
}
