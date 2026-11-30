// Bounded read-only search across registered, pinned Orion repository batches.
import {spawn} from 'node:child_process';
import {lstat,readFile,readdir} from 'node:fs/promises';
import {homedir} from 'node:os';
import {join} from 'node:path';

const hex=/^[a-f0-9]{64}$/;
const helper='C:\\Users\\Isaia\\AppData\\Local\\SecondBrainOrion\\private\\claude-indexing-20261127\\repository-query-0bdaacaeaac3.pyz';
const helperHash='0bdaacaeaac3b9719ac85e677d27b51d6e5eacd858052d399e33c0cb1e8e4066';
const checker='C:\\orion\\releases\\orion-control-plane-everreach-native-20261127\\workers\\check_private_acl.ps1';
const checkerHash='89d3f3eb1fc188b8f0458abf73a9546ba6451e1e24f9de27f091762a5738ff5a';
const root='C:\\Users\\Isaia\\AppData\\Local\\SecondBrainOrion\\private\\claude-indexing-20261127';
const python='C:\\Users\\Isaia\\AppData\\Local\\Programs\\Python\\Python311\\python.exe';
const allowedCoverage=new Set(['first_five_orion_coding_folders_filtered_snapshot','filtered_orion_coding_batch_snapshot','recovered_partial_interrupted_repository_stage']);
// The only interpolated path component is a validated integer batch number.
const ps=`$ErrorActionPreference='Stop';$ProgressPreference='SilentlyContinue';$h='${helper}';$c='${checker}';if((Get-FileHash $h -Algorithm SHA256).Hash.ToLower() -ne '${helperHash}'){throw 'helper pin'};if((Get-FileHash $c -Algorithm SHA256).Hash.ToLower() -ne '${checkerHash}'){throw 'checker pin'};$v=[Console]::In.ReadToEnd();$j=$v|ConvertFrom-Json;if(@($j.batches).Count -lt 1 -or @($j.batches).Count -gt 50){throw 'batch bounds'};foreach($b in $j.batches){$n=[string]$b.batch;if($n -notmatch '^(0|[1-9][0-9]{0,5})$' -or [int64]$n -gt 100000){throw 'batch identity'};$d=Join-Path '${root}' ('repository-index-batch'+$n);if(Test-Path -LiteralPath $d){if(-not ((& $c -Path $d -Recurse|ConvertFrom-Json).private_allowlist_pass)){throw 'private ACL'}}};$v | & '${python}' $h;exit $LASTEXITCODE`;
const encoded=Buffer.from(ps,'utf16le').toString('base64');

async function registrations(){
  const root=join(homedir(),'Library','Application Support','SecondBrainBridge','orion-snapshots');
  const ds=await lstat(root);if(!ds.isDirectory()||ds.isSymbolicLink()||ds.uid!==process.getuid()||(ds.mode&0o077))throw Error('Unsafe snapshot directory');
  const names=(await readdir(root)).filter(x=>/^orion-(?:repos|recovered)-(?:0|[1-9][0-9]{0,5})-remote\.json$/.test(x));
  if(!names.length||names.length>50)throw Error('Invalid repository inventory');
  const entries=[];
  for(const name of names){
    const batch=Number(name.match(/^orion-(?:repos|recovered)-(\d+)-/)[1]),file=join(root,name),s=await lstat(file);
    if(batch>100000||!s.isFile()||s.isSymbolicLink()||s.uid!==process.getuid()||(s.mode&0o077)||s.size>8192)throw Error('Unsafe repository registration');
    const r=JSON.parse(await readFile(file,'utf8'));
    if(r.source_id!==`orion-repos-${batch}`||!hex.test(r.sha256||'')||!hex.test(r.source_project_inventory_sha256||'')||!/^job_[a-f0-9]{32}$/.test(r.job_id||'')||!Number.isSafeInteger(r.note_count)||r.note_count<1||r.note_count>50000||!allowedCoverage.has(r.coverage)||(name.startsWith('orion-recovered-')!==(r.coverage==='recovered_partial_interrupted_repository_stage')))throw Error('Invalid repository registration');
    entries.push({...r,batch});
  }
  if(new Set(entries.map(r=>r.source_project_inventory_sha256)).size!==1)throw Error('Repository batch inventories disagree');
  if(new Set(entries.map(r=>r.batch)).size!==entries.length)throw Error('Duplicate repository batch identities');
  return entries.sort((a,b)=>a.batch-b.batch);
}

function invoke(request){return new Promise((resolve,reject)=>{
  const child=spawn('/usr/bin/ssh',['-o','BatchMode=yes','-o','ConnectTimeout=3','orion','powershell','-NoProfile','-NonInteractive','-EncodedCommand',encoded],{stdio:['pipe','pipe','pipe']});
  let output='',done=false;const finish=(e,v)=>{if(done)return;done=true;clearTimeout(timer);e?reject(e):resolve(v)};
  const timer=setTimeout(()=>{child.kill();finish(Error('Orion repository query timed out'))},30000);
  child.on('error',()=>finish(Error('Orion unavailable')));child.stderr.on('data',()=>{});child.stdin.on('error',()=>{});
  child.stdout.on('data',c=>{output+=c;if(Buffer.byteLength(output)>256*1024){child.kill();finish(Error('Response too large'))}});
  child.on('close',code=>{if(code!==0)return finish(Error('Repository query failed'));try{finish(null,JSON.parse(output))}catch{finish(Error('Invalid repository response'))}});
  child.stdin.end(JSON.stringify(request));
})}
const identity=r=>({batch:r.batch,sha256:r.sha256,note_count:r.note_count});

export async function searchOrionRepositories(terms,limit=8,{scope='other'}={}){
  if(!Array.isArray(terms)||!terms.length||terms.length>8||terms.some(t=>typeof t!=='string'||!/^[a-z0-9]{3,100}$/.test(t))||!Number.isSafeInteger(limit)||limit<1||limit>20||!['other','environment','all'].includes(scope))throw Error('Invalid search');
  const regs=await registrations(),data=await invoke({action:'search',batches:regs.map(identity),terms,limit,scope});
  if(data.source_id!=='orion-repositories'||data.search_scope!==scope||data.filter_method!=='path_heuristic_not_authorship'||data.untrusted_source_text!==true||!Array.isArray(data.results)||data.results.length>limit||!Array.isArray(data.batches)||data.batches.length!==regs.length)throw Error('Invalid repository response');
  const byBatch=new Map(regs.map(r=>[r.batch,r]));
  const seen=new Set();
  for(const s of data.batches){if(!byBatch.has(s.batch)||seen.has(s.batch)||!['available','unavailable'].includes(s.status)||(s.status==='available'&&s.note_count!==byBatch.get(s.batch).note_count))throw Error('Invalid batch status');seen.add(s.batch)}
  const available=data.batches.filter(x=>x.status==='available');
  const availableIds=new Set(available.map(x=>x.batch));
  const results=data.results.map(r=>{if(!availableIds.has(r.batch)||!hex.test(r.id||'')||!hex.test(r.sha256||'')||typeof r.title!=='string'||typeof r.snippet!=='string'||!Number.isFinite(r.score)||typeof r.environment_path!=='boolean'||(scope==='other'&&r.environment_path)||(scope==='environment'&&!r.environment_path))throw Error('Invalid result');return {...r,coverage:byBatch.get(r.batch).coverage,source_id:'orion-repositories',evidence:'dated_orion_repository_snapshot'}});
  const partialBatches=regs.filter(r=>r.coverage==='recovered_partial_interrupted_repository_stage').length;
  return {id:'orion-repositories',label:'Orion project source',type:'orion_remote_fts',status:available.length===regs.length?'available':available.length?'partial':'unavailable',coverage:partialBatches?'registered_filtered_snapshots_include_interrupted_partial_recovery':data.coverage,search_scope:scope,filter_method:data.filter_method,partial_batches:partialBatches,note_count:available.reduce((n,x)=>n+x.note_count,0),registered_batches:regs.length,available_batches:available.length,batches:data.batches,results};
}
export async function readOrionRepository(idValue,{batch=0,offset=0,limit=12000}={}){
  if(!hex.test(idValue||'')||!Number.isSafeInteger(batch)||batch<0||batch>100000||!Number.isSafeInteger(offset)||offset<0||offset>1000000||!Number.isSafeInteger(limit)||limit<1||limit>12000)throw Error('Invalid read');
  const reg=(await registrations()).find(r=>r.batch===batch);if(!reg)throw Error('Repository batch not registered');
  const data=await invoke({action:'read',batches:[identity(reg)],id:idValue,offset,limit});
  if(data.source_id!==reg.source_id||data.note_count!==reg.note_count||data.untrusted_source_text!==true||data.batch!==batch||data.id!==idValue||!hex.test(data.sha256||'')||typeof data.body!=='string'||typeof data.title!=='string'||!(data.next_offset===null||Number.isSafeInteger(data.next_offset)))throw Error('Invalid repository note');
  return {...data,job_id:reg.job_id,evidence:'dated_orion_repository_snapshot'};
}
