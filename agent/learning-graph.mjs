// Small, append-only Obsidian projection of shared learning metadata.
// The authoritative records remain in the memory vault or private outbox.
import { createHash } from 'node:crypto';
import { lstat, mkdir, mkdtemp, readFile, readdir, rename, rm } from 'node:fs/promises';
import { homedir } from 'node:os';
import { dirname, join } from 'node:path';
import { createRecord } from './atomic-record.mjs';
import { listSharedLearnings } from './learning-access.mjs';

export const defaultProjectionVault = () => join(homedir(),'Library','Application Support','SecondBrainBridge','projections','Obsidian-20261130-overview-v4');
const relativeRoot='Second Brain Projection/Shared Agent Learnings';
const safeText=s=>String(s).replace(/[\r\n\[\]|<>`]/g,' ').replace(/\s+/g,' ').trim();
const projectId=s=>createHash('sha256').update(s).digest('hex').slice(0,24);
const label=s=>safeText(s).replace(/[^a-zA-Z0-9 -]/g,' ').replace(/\s+/g,' ').trim().slice(0,45)||'Untitled';
const marker='readable-v2\n';

async function directory(path,{privateMode=false,create=false}={}) {
  if(create)try{await mkdir(path,{mode:0o700})}catch(error){if(error.code!=='EEXIST')throw error}
  const st=await lstat(path);
  if(!st.isDirectory()||st.isSymbolicLink()||st.uid!==process.getuid()||(privateMode&&(st.mode&0o077)))throw new Error('Unsafe projection directory');
}

export function learningGraphPlan(state,root,{legacy=false}={}) {
  const projects=join(root,'Projects'),notes=join(root,'Candidates');
  const plan=new Map(),rootName='Shared-Learning-Hub';
  const put=(path,content)=>{if(plan.has(path))throw new Error('Projection filename collision');plan.set(path,content)};
  put(join(root,rootName+'.md'),'# Shared learning candidates\n\nGenerated project membership links. The source records are unverified candidates; use their workbench links for current details.\n');
  const uniqueProjects=new Map();
  for(const candidate of state.candidates){
    if(!/^[a-f0-9]{24}$/.test(candidate.id)||typeof candidate.project!=='string')throw new Error('Invalid learning candidate');
    const id=projectId(candidate.project),previous=uniqueProjects.get(id);
    if(previous!==undefined&&previous!==candidate.project)throw new Error('Project identifier collision');
    uniqueProjects.set(id,candidate.project);
    const projectName=legacy?`Project-${id}`:`Project ${label(candidate.project)} ${id.slice(0,8)}`,heading=safeText(candidate.title)||'Untitled candidate',project=safeText(candidate.project)||'Unnamed project';
    const text=`# ${heading}\n\nStatus: unverified learning candidate.\n\nProject: [[${relativeRoot}/Projects/${projectName}|${project}]]\n\n[Open the current learning record](http://127.0.0.1:8842/?learning=${candidate.id})\n`;
    put(join(notes,legacy?`Learning-${candidate.id}.md`:`Learning ${label(candidate.title)} ${candidate.id.slice(0,8)}.md`),text);
  }
  for(const [id,name] of uniqueProjects){
    const text=`# ${safeText(name)||'Unnamed project'}\n\nProject membership of shared learning candidates; links are not inferred semantic relationships.\n\n[[${relativeRoot}/${rootName}|Shared learning candidates]]\n`;
    put(join(projects,legacy?`Project-${id}.md`:`Project ${label(name)} ${id.slice(0,8)}.md`),text);
  }
  if(!legacy)put(join(root,'.projection-version'),marker);
  return {plan,projectCount:uniqueProjects.size};
}

async function publishPlan(plan) {
  // Preflight all existing files before adding anything. Never replace a
  // modified/generated file and never remove old nodes when a source is offline.
  for(const [path,expected] of plan){
    try{const st=await lstat(path);if(!st.isFile()||st.isSymbolicLink()||st.uid!==process.getuid()||st.size>32768||await readFile(path,'utf8')!==expected)throw new Error('Projection file conflicts with existing content')}
    catch(error){if(error.code!=='ENOENT')throw error}
  }
  let created=0;
  for(const [path,content] of plan){
    if(await createRecord(path,content))created++;
    else {const st=await lstat(path);if(!st.isFile()||st.isSymbolicLink()||await readFile(path,'utf8')!==content)throw new Error('Projection changed during publish')}
  }
  return created;
}

export async function projectLearnings({vault=defaultProjectionVault(),learningOptions={}}={}) {
  await directory(vault,{privateMode:true});
  const parent=join(vault,'Second Brain Projection'); await directory(parent);
  const root=join(parent,'Shared Agent Learnings'); await directory(root,{privateMode:true,create:true});
  const present=await readdir(root);
  if(present.length&&!present.includes('.projection-version'))throw new Error('Legacy projection requires verified migration');
  if(present.includes('.projection-version')){const file=join(root,'.projection-version'),st=await lstat(file);if(!st.isFile()||st.isSymbolicLink()||await readFile(file,'utf8')!==marker)throw new Error('Unknown projection version')}
  await directory(join(root,'Projects'),{privateMode:true,create:true});await directory(join(root,'Candidates'),{privateMode:true,create:true});
  const state=await listSharedLearnings(learningOptions,1000),{plan,projectCount}=learningGraphPlan(state,root);
  const created=await publishPlan(plan);
  return {vault,generated_folder:root,candidates:state.candidates.length,projects:projectCount,created,
    vault_available:state.vault_available,pending_sync:state.pending_count,pending_count_basis:state.pending_count_basis,pending_count_note:state.pending_count_note,coverage:'bounded_candidate_project_membership_not_semantic_graph',removal:'append_only_no_deletions'};
}

async function exactTree(root,plan) {
  const observed=new Set();
  for(const dir of [root,join(root,'Candidates'),join(root,'Projects')]){
    await directory(dir,{privateMode:true});
    for(const name of await readdir(dir)){
      const path=join(dir,name),info=await lstat(path);
      if(info.isDirectory()&&!info.isSymbolicLink()&&dir===root&&['Candidates','Projects'].includes(name))continue;
      if(!info.isFile()||info.isSymbolicLink()||info.uid!==process.getuid()||!plan.has(path)||info.size>32768||await readFile(path,'utf8')!==plan.get(path))throw new Error('Legacy projection contains modified or unexpected content');
      observed.add(path);
    }
  }
  if(observed.size!==plan.size)throw new Error('Legacy projection is incomplete or source records changed');
}

// Call only with the workbench projection scheduler stopped. Verify every
// legacy byte and preserve the whole old tree outside the vault for rollback.
export async function migrateLegacyProjection({vault=defaultProjectionVault(),learningOptions={}}={}) {
  await directory(vault,{privateMode:true});const parent=join(vault,'Second Brain Projection');await directory(parent);
  const root=join(parent,'Shared Agent Learnings');await directory(root,{privateMode:true});
  const storage=dirname(vault);await directory(storage,{privateMode:true});
  const backups=join(storage,'.learning-graph-backups');await directory(backups,{privateMode:true,create:true});
  const state=await listSharedLearnings(learningOptions,1000),legacy=learningGraphPlan(state,root,{legacy:true});
  await exactTree(root,legacy.plan);
  const stage=await mkdtemp(join(storage,'.learning-graph-stage-'));
  let moved=false,installed=false;const backup=join(backups,'legacy-'+stage.split('stage-').pop());
  try {
    await directory(join(stage,'Projects'),{privateMode:true,create:true});await directory(join(stage,'Candidates'),{privateMode:true,create:true});
    const readable=learningGraphPlan(state,stage);await publishPlan(readable.plan);
    await exactTree(root,legacy.plan);
    await rename(root,backup);moved=true;
    try{await rename(stage,root);installed=true}catch(error){await rename(backup,root);moved=false;throw error}
    await exactTree(root,learningGraphPlan(state,root).plan);
    return {vault,backup,candidates:state.candidates.length,projects:readable.projectCount,installed:true,backup_retained:true};
  } finally {
    if(!installed)await rm(stage,{recursive:true,force:true});
    // If verification after installation fails, retain both trees for manual
    // reconciliation rather than replacing or deleting either one.
    if(moved&&!installed)throw new Error('Legacy projection moved; inspect retained backup');
  }
}

export function startLearningGraph({intervalMs=300000,options={}}={}) {
  if(!Number.isSafeInteger(intervalMs)||intervalMs<1000)throw new Error('Invalid projection interval');
  let stopped=false,inflight=null,rerun=false;
  const state={last_attempt_at:null,last_result:null,last_error:null};
  const run=()=>{
    if(stopped)return Promise.resolve(null);
    if(inflight){rerun=true;return inflight}
    state.last_attempt_at=new Date().toISOString();
    inflight=projectLearnings(options).then(result=>{state.last_result=result;state.last_error=null;return result})
      .catch(error=>{state.last_result=null;state.last_error=error.code||'projection_failed';return null}).finally(()=>{
        inflight=null;if(rerun&&!stopped){rerun=false;const timer=setTimeout(()=>{void run()},0);timer.unref()}
      });
    return inflight;
  };
  const timer=setInterval(()=>{void run()},intervalMs);timer.unref();void run();
  return {trigger:run,status:()=>({...state}),close:()=>{stopped=true;clearInterval(timer)}};
}
