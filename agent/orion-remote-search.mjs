// Authenticated, bounded read-only search on Orion; no remote shell input comes
// from the user's query and no complete index is copied to the Mac.
import { spawn } from 'node:child_process';
import { lstat, readFile } from 'node:fs/promises';
import { homedir } from 'node:os';
import { join } from 'node:path';

const graphVault='Obsidian-20261127-full-v1';
const scriptHash='c669ae35e7da91f3986bb0c9c5635f4669fa8079319d00fb254e0af3ede6aa1c';
const script='C:\\Users\\Isaia\\AppData\\Local\\SecondBrainOrion\\private\\claude-indexing-20261127\\query-snapshot-c669ae35-v1.py';
const python='C:\\Users\\Isaia\\AppData\\Local\\Programs\\Python\\Python311\\python.exe';
const command=`$ErrorActionPreference='Stop';$s='${script}';if((Get-FileHash -LiteralPath $s -Algorithm SHA256).Hash.ToLower() -ne '${scriptHash}'){throw 'query pin mismatch'};$v=[Console]::In.ReadToEnd();$v | & '${python}' $s;exit $LASTEXITCODE`;
const encoded=Buffer.from(command,'utf16le').toString('base64');

async function registration() {
  const root=join(homedir(),'Library','Application Support','SecondBrainBridge','orion-snapshots');
  const dir=await lstat(root);
  if(!dir.isDirectory()||dir.isSymbolicLink()||dir.uid!==process.getuid()||(dir.mode&0o077))throw new Error('unsafe remote index directory');
  const path=join(root,'obsidian-full-remote.json'),info=await lstat(path);
  if(!info.isFile()||info.isSymbolicLink()||info.uid!==process.getuid()||(info.mode&0o077)||info.size>8192)throw new Error('unsafe remote index registration');
  const m=JSON.parse(await readFile(path,'utf8'));
  if(m.source_id!=='obsidian-full'||m.vault!==graphVault||!/^wrk_[a-f0-9]{32}$/.test(m.job_id||'')||!/^[a-f0-9]{64}$/.test(m.sha256||'')||!Number.isSafeInteger(m.note_count)||m.note_count<1||m.note_count>100000)throw new Error('invalid remote index registration');
  return m;
}

function query(request) {
  return new Promise((resolve,reject)=>{
    const child=spawn('/usr/bin/ssh',['-o','BatchMode=yes','-o','ConnectTimeout=3','orion','powershell','-NoProfile','-NonInteractive','-EncodedCommand',encoded],{stdio:['pipe','pipe','pipe']});
    let stdout='',stderr='',finished=false;
    const finish=(error,value)=>{if(finished)return;finished=true;clearTimeout(timer);if(error)reject(error);else resolve(value)};
    const timer=setTimeout(()=>{child.kill();finish(new Error('Orion query timed out'))},8000);
    child.on('error',()=>finish(new Error('Orion connection unavailable')));
    child.stdout.on('data',chunk=>{stdout+=chunk;if(Buffer.byteLength(stdout)>256*1024){child.kill();finish(new Error('Orion response exceeded limit'))}});
    child.stderr.on('data',chunk=>{if(stderr.length<8192)stderr+=chunk});
    child.on('close',code=>{
      if(code!==0)return finish(new Error('Orion query failed'));
      try{finish(null,JSON.parse(stdout))}catch{finish(new Error('Invalid Orion response'))}
    });
    child.stdin.on('error',()=>{});
    child.stdin.end(JSON.stringify(request));
  });
}

export async function searchOrionGraph(terms,limit=8) {
  if(!Array.isArray(terms)||!terms.length||terms.length>8||terms.some(t=>typeof t!=='string'||!/^[a-z0-9]{3,100}$/.test(t))||!Number.isSafeInteger(limit)||limit<1||limit>20)throw new Error('Invalid query bounds');
  const m=await registration();
  const data=await query({job_id:m.job_id,source_id:m.source_id,sha256:m.sha256,terms,limit});
  if(data.source_id!==m.source_id||data.job_id!==m.job_id||data.artifact_sha256!==m.sha256||data.note_count!==m.note_count||!Array.isArray(data.results)||data.results.length>limit)throw new Error('Orion response identity mismatch');
  const results=data.results.map(x=>{
    if(typeof x.relative_path!=='string'||x.relative_path.startsWith('/')||x.relative_path.includes('\\')||x.relative_path.split('/').some(p=>!p||p==='.'||p==='..')||typeof x.title!=='string'||typeof x.snippet!=='string'||!/^[a-f0-9]{64}$/.test(x.sha256||''))throw new Error('Invalid Orion result');
    return {source_id:'orion-graph',title:x.title,snippet:x.snippet,path:x.relative_path,sha256:x.sha256,evidence:'orion_private_index_query',
      ...(/\.md$/i.test(x.relative_path)?{obsidian_url:`obsidian://open?vault=${encodeURIComponent(graphVault)}&file=${encodeURIComponent(x.relative_path.replace(/\.md$/i,''))}`}:{})};
  });
  return {id:'orion-graph',label:'Obsidian graph · live Orion query',type:'orion_remote_fts',status:'available',coverage:data.coverage,indexed_at:data.indexed_at,job_id:m.job_id,note_count:data.note_count,results};
}
