// Dated, manually recorded observations, not live provider health checks.
import {randomBytes} from 'node:crypto';
import {lstat, mkdir, readFile, readdir} from 'node:fs/promises';
import {homedir} from 'node:os';
import {join} from 'node:path';
import {createRecord} from './atomic-record.mjs';

const base=join(homedir(),'Library','Application Support','SecondBrainBridge');
const defaultRoot=join(base,'agent-observations');
const definitions={
  codex_local_recall:{name:'Codex',state:'observed',detail:'A Codex session discovered skills and searched shared local/Orion sources. This does not prove future sessions will do so.'},
  chatgpt_connector_offline:{name:'ChatGPT',state:'offline',detail:'The installed SecondBrainBridge connector reported its Mac agent offline. The hosted connection was not repaired.'},
  chatgpt_connector_internal_error_20261204:{name:'ChatGPT',state:'error',detail:'On December 4, the installed connector returned MCP internal errors for read-only list and search calls. The cause and hosted retrieval remain unverified.'},
  claude_code_local_mcp_learning_20261129:{name:'Claude Code',state:'observed',detail:'On November 29, Claude Code used the local MCP to search and read sources, then saved a learning candidate. This does not prove future sessions will use it.'},
  claude_code_local_mcp_recall_20261204:{name:'Claude Code',state:'observed',detail:'On December 4, a Claude Code session searched shared MCP sources and read a dated Orion memory snapshot. Its interpretation of freshness was wrong; behavior after the metadata correction was not retested.'},
};
const defaults=[
  {name:'Codex',state:'unverified',detail:'A local MCP registration alone does not establish a successful agent session.'},
  {name:'ChatGPT',state:'unverified',detail:'Hosted connector retrieval has not been checked in this observation.'},
  {name:'Claude Code',state:'unverified',detail:'The MCP is configured locally; an actual shared-brain session has not been verified here.'},
  {name:'Claude',state:'unverified',detail:'Hosted Claude retrieval and write-back have not been verified.'},
];

async function privateDir(path,create=false){
  if(create)try{await mkdir(path,{mode:0o700})}catch(e){if(e.code!=='EEXIST')throw e}
  const s=await lstat(path);if(!s.isDirectory()||s.isSymbolicLink()||s.uid!==process.getuid()||(s.mode&0o077))throw new Error('Unsafe observation directory');
}

// Only call after observing the exact named condition. This is deliberately not
// exposed as an agent or HTTP tool: a model assertion alone is not evidence.
export async function recordAgentObservation(kind,{root=defaultRoot}={}){
  if(!Object.hasOwn(definitions,kind))throw new Error('Invalid observation kind');
  await privateDir(root===defaultRoot?base:join(root,'..'));await privateDir(root,true);
  const observed_at=new Date().toISOString(),name=Date.now()+'-'+randomBytes(8).toString('hex')+'.json';
  const record=JSON.stringify({version:1,kind,observed_at})+'\n';
  if(!await createRecord(join(root,name),record))throw new Error('Observation collision');
  return {kind,observed_at};
}

export async function agentObservations({root=defaultRoot}={}){
  try{await privateDir(root)}catch(e){if(e.code==='ENOENT')return defaults;throw e}
  const names=(await readdir(root)).filter(n=>/^\d{13}-[a-f0-9]{16}\.json$/.test(n)).sort();
  if(names.length>1000)throw new Error('Observation inventory exceeds limit');
  const latest=new Map();
  for(const name of names){
    const path=join(root,name),st=await lstat(path);
    if(!st.isFile()||st.isSymbolicLink()||st.uid!==process.getuid()||(st.mode&0o077)||st.size>1024)throw new Error('Unsafe observation record');
    const r=JSON.parse(await readFile(path,'utf8'));
    if(Object.keys(r).sort().join(',')!=='kind,observed_at,version'||r.version!==1||!Object.hasOwn(definitions,r.kind)||typeof r.observed_at!=='string'||!Number.isFinite(Date.parse(r.observed_at))||Date.parse(r.observed_at)>Date.now()+60000)throw new Error('Invalid observation record');
    const def=definitions[r.kind],current=latest.get(def.name);
    if(!current||r.observed_at>current.observed_at)latest.set(def.name,{...def,observed_at:r.observed_at});
  }
  return defaults.map(x=>latest.get(x.name)||x);
}
