// Small, append-only Obsidian projection of shared learning metadata.
// The authoritative records remain in the memory vault or private outbox.
import { createHash } from 'node:crypto';
import { lstat, mkdir, readFile } from 'node:fs/promises';
import { homedir } from 'node:os';
import { join } from 'node:path';
import { createRecord } from './atomic-record.mjs';
import { listSharedLearnings } from './learning-access.mjs';

export const defaultProjectionVault = () => join(homedir(),'Library','Application Support','SecondBrainBridge','projections','Obsidian-20261130-overview-v4');
const relativeRoot='Second Brain Projection/Shared Agent Learnings';
const safeText=s=>String(s).replace(/[\r\n\[\]|<>`]/g,' ').replace(/\s+/g,' ').trim();
const projectId=s=>createHash('sha256').update(s).digest('hex').slice(0,24);

async function directory(path,{privateMode=false,create=false}={}) {
  if(create)try{await mkdir(path,{mode:0o700})}catch(error){if(error.code!=='EEXIST')throw error}
  const st=await lstat(path);
  if(!st.isDirectory()||st.isSymbolicLink()||st.uid!==process.getuid()||(privateMode&&(st.mode&0o077)))throw new Error('Unsafe projection directory');
}

export async function projectLearnings({vault=defaultProjectionVault(),learningOptions={}}={}) {
  // The vault is an existing owner-private projection; never create it or
  // change its graph settings. The small generated subdirectory is private.
  await directory(vault,{privateMode:true});
  const parent=join(vault,'Second Brain Projection'); await directory(parent);
  const root=join(parent,'Shared Agent Learnings'); await directory(root,{privateMode:true,create:true});
  const projects=join(root,'Projects'),notes=join(root,'Candidates');
  await directory(projects,{privateMode:true,create:true});await directory(notes,{privateMode:true,create:true});
  const state=await listSharedLearnings(learningOptions,1000);
  const plan=new Map(),rootName='Shared-Learning-Hub';
  plan.set(join(root,rootName+'.md'),'# Shared learning candidates\n\nGenerated project membership links. The source records are unverified candidates; use their workbench links for current details.\n');
  const uniqueProjects=new Map();
  for(const candidate of state.candidates){
    if(!/^[a-f0-9]{24}$/.test(candidate.id)||typeof candidate.project!=='string')throw new Error('Invalid learning candidate');
    const id=projectId(candidate.project),previous=uniqueProjects.get(id);
    if(previous!==undefined&&previous!==candidate.project)throw new Error('Project identifier collision');
    uniqueProjects.set(id,candidate.project);
    const projectName=`Project-${id}`,heading=safeText(candidate.title)||'Untitled candidate',project=safeText(candidate.project)||'Unnamed project';
    const text=`# ${heading}\n\nStatus: unverified learning candidate.\n\nProject: [[${relativeRoot}/Projects/${projectName}|${project}]]\n\n[Open the current learning record](http://127.0.0.1:8842/?learning=${candidate.id})\n`;
    plan.set(join(notes,`Learning-${candidate.id}.md`),text);
  }
  for(const [id,name] of uniqueProjects){
    const text=`# ${safeText(name)||'Unnamed project'}\n\nProject membership of shared learning candidates; links are not inferred semantic relationships.\n\n[[${relativeRoot}/${rootName}|Shared learning candidates]]\n`;
    plan.set(join(projects,`Project-${id}.md`),text);
  }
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
  return {vault,generated_folder:root,candidates:state.candidates.length,projects:uniqueProjects.size,created,
    vault_available:state.vault_available,pending_sync:state.pending_count,coverage:'bounded_candidate_project_membership_not_semantic_graph',removal:'append_only_no_deletions'};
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
