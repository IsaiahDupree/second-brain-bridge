// Read-only, paginated folder membership from the private pinned Orion graph.
import {spawn} from 'node:child_process';
import {lstat,readFile} from 'node:fs/promises';
import {homedir} from 'node:os';
import {join} from 'node:path';

const hex=/^[a-f0-9]{64}$/, folderId=/^[a-f0-9]{16}$/;
const base='C:\\Users\\Isaia\\AppData\\Local\\SecondBrainOrion\\private\\claude-indexing-20261127';
const helper=`${base}\\repository-browser-query-21f934c6.pyz`;
const helperHash='21f934c6c0e18a69e9ab4e4ee420531a6da3774f3a2d5b7e55d087f91ae9ba46';
const index=`${base}\\repository-browser-20261130-v1.sqlite`;
const checker='C:\\orion\\releases\\orion-control-plane-everreach-native-20261127\\workers\\check_private_acl.ps1';
const checkerHash='89d3f3eb1fc188b8f0458abf73a9546ba6451e1e24f9de27f091762a5738ff5a';
const python='C:\\Users\\Isaia\\AppData\\Local\\Programs\\Python\\Python311\\python.exe';
const ps=`$ErrorActionPreference='Stop';$ProgressPreference='SilentlyContinue';$h='${helper}';$c='${checker}';$i='${index}';if((Get-FileHash $h -Algorithm SHA256).Hash.ToLower() -ne '${helperHash}' -or (Get-FileHash $c -Algorithm SHA256).Hash.ToLower() -ne '${checkerHash}'){throw 'helper pin'};foreach($x in @($h,$i)){if(-not ((& $c -Path $x|ConvertFrom-Json).private_allowlist_pass)){throw 'private ACL'}};$v=[Console]::In.ReadToEnd();$v | & '${python}' $h;exit $LASTEXITCODE`;
const encoded=Buffer.from(ps,'utf16le').toString('base64');

async function registration(){
  const root=join(homedir(),'Library','Application Support','SecondBrainBridge','orion-snapshots');
  const ds=await lstat(root);if(!ds.isDirectory()||ds.isSymbolicLink()||ds.uid!==process.getuid()||(ds.mode&0o077))throw Error('Unsafe registration directory');
  const p=join(root,'repository-browser-remote.json'),s=await lstat(p);
  if(!s.isFile()||s.isSymbolicLink()||s.uid!==process.getuid()||(s.mode&0o077)||s.size>8192)throw Error('Unsafe registration');
  const r=JSON.parse(await readFile(p,'utf8'));
  if(r.format!=='repository-browser-v1'||!hex.test(r.sha256||'')||!hex.test(r.projection_sha256||'')||!/^job_[a-f0-9]{32}$/.test(r.job_id||'')||!Number.isSafeInteger(r.files)||r.files<1||!Number.isSafeInteger(r.folders)||r.folders<1)throw Error('Invalid registration');
  return r;
}

function invoke(request){return new Promise((resolve,reject)=>{
  const child=spawn('/usr/bin/ssh',['-o','BatchMode=yes','-o','ConnectTimeout=3','orion','powershell','-NoProfile','-NonInteractive','-EncodedCommand',encoded],{stdio:['pipe','pipe','pipe']});
  let output='',done=false;const finish=(e,v)=>{if(done)return;done=true;clearTimeout(timer);e?reject(e):resolve(v)};
  const timer=setTimeout(()=>{child.kill();finish(Error('Orion folder query timed out'))},30000);
  child.on('error',()=>finish(Error('Orion unavailable')));child.stderr.on('data',()=>{});child.stdin.on('error',()=>{});
  child.stdout.on('data',c=>{output+=c;if(Buffer.byteLength(output)>256*1024){child.kill();finish(Error('Response too large'))}});
  child.on('close',code=>{if(code!==0)return finish(Error('Folder query failed'));try{finish(null,JSON.parse(output))}catch{finish(Error('Invalid folder response'))}});
  child.stdin.end(JSON.stringify(request));
})}

export async function browseOrionRepository(folder,{offset=0,limit=50,scope='other'}={}){
  if(typeof folder!=='string'||!folderId.test(folder)||!Number.isSafeInteger(offset)||offset<0||offset>1000000||!Number.isSafeInteger(limit)||limit<1||limit>100||!['all','other','environment'].includes(scope))throw Error('Invalid folder or page');
  const reg=await registration(),d=await invoke({sha256:reg.sha256,folder,offset,limit,scope});
  if(d.folder_id!==folder||d.projection_sha256!==reg.projection_sha256||d.untrusted_source_text!==true||d.offset!==offset||d.scope!==scope||typeof d.name!=='string'||!Number.isSafeInteger(d.total)||d.total<0||!Number.isSafeInteger(d.all_count)||!Number.isSafeInteger(d.environment_count)||d.environment_count>d.all_count||!Array.isArray(d.files)||d.files.length>limit||!(d.next_offset===null||Number.isSafeInteger(d.next_offset)))throw Error('Invalid folder response');
  for(const f of d.files)if(typeof f.path!=='string'||!hex.test(f.id||'')||!Number.isSafeInteger(f.batch)||f.batch<0||f.batch>100000||typeof f.environment_path!=='boolean'||!['filtered_orion_coding_batch_snapshot','recovered_partial_interrupted_repository_stage'].includes(f.coverage))throw Error('Invalid file record');
  return {...d,job_id:reg.job_id,evidence:'dated_orion_repository_membership'};
}
