// Read an existing private bridge snapshot. Never refresh or recreate a vault.
import { createHash } from 'node:crypto';
import { lstat, readlink, realpath } from 'node:fs/promises';
import { homedir } from 'node:os';
import { dirname, isAbsolute, join, normalize, resolve, sep } from 'node:path';

const home=homedir();
const defaults={sourcePath:join(home,'.memory','vault'),cacheDir:join(home,'Library','Application Support','SecondBrainBridge')};

export async function memorySnapshotLocation({sourcePath=defaults.sourcePath,cacheDir=defaults.cacheDir}={}) {
  let root, sourceAvailable=true;
  try { root=await realpath(sourcePath); }
  catch(error) {
    if(error.code!=='ENOENT')throw error;
    const info=await lstat(sourcePath);
    if(!info.isSymbolicLink())throw error;
    root=resolve(dirname(sourcePath),await readlink(sourcePath));
    sourceAvailable=false;
  }
  const dir=await lstat(cacheDir);
  if(!dir.isDirectory()||dir.isSymbolicLink()||dir.uid!==process.getuid()||(dir.mode&0o077))throw new Error('Unsafe snapshot directory');
  const path=join(cacheDir,createHash('sha256').update(root).digest('hex').slice(0,20)+'.sqlite');
  const file=await lstat(path);
  if(!file.isFile()||file.isSymbolicLink()||file.uid!==process.getuid()||(file.mode&0o077)||file.size>32*1024*1024)throw new Error('Unsafe memory snapshot');
  return {root,path,source_available:sourceAvailable};
}

function checkedRelative(rel) {
  if(typeof rel!=='string'||!rel||rel.length>4096||rel.includes('\0')||rel.includes('\\')||isAbsolute(rel)||normalize(rel)!==rel||rel==='..'||rel.startsWith('..'+sep)||! /\.(md|markdown|txt)$/i.test(rel))throw new Error('Invalid snapshot note path');
  return rel;
}

async function openSnapshot(options) {
  const location=await memorySnapshotLocation(options),{DatabaseSync}=await import('node:sqlite');
  const db=new DatabaseSync(location.path,{readOnly:true});
  try {
    const indexedAt=db.prepare("SELECT value FROM metadata WHERE key='indexed_at'").get()?.value;
    const notes=db.prepare('SELECT count(*) AS n FROM notes').get().n;
    if(!indexedAt||!Number.isFinite(Date.parse(indexedAt))||notes>10000)throw new Error('Memory snapshot metadata invalid');
    return {...location,db,indexed_at:indexedAt,note_count:notes};
  } catch(error) {db.close();throw error;}
}

export async function memorySnapshotStatus(options) {
  const state=await openSnapshot(options);
  try {return {root:state.root,source_available:state.source_available,indexed_at:state.indexed_at,notes:state.note_count};}
  finally {state.db.close();}
}

export async function searchMemorySnapshot(terms,limit=8,options) {
  if(!Array.isArray(terms)||!terms.length||terms.length>8||terms.some(t=>!/^[a-z0-9]{3,100}$/.test(t)))throw new Error('Invalid search terms');
  const state=await openSnapshot(options);
  try {
    const clauses=terms.map(()=>'(lower(title) LIKE ? OR lower(text) LIKE ?)').join(' OR ');
    const params=terms.flatMap(t=>[`%${t}%`,`%${t}%`]);
    const ranking=terms.map(()=>'(CASE WHEN lower(title) LIKE ? THEN 4 ELSE 0 END + CASE WHEN lower(text) LIKE ? THEN 1 ELSE 0 END)').join(' + ');
    const rows=state.db.prepare(`SELECT rel,title,mtime,substr(text,max(1,instr(lower(text),?)-100),500) AS snippet FROM notes WHERE ${clauses} ORDER BY (${ranking}) DESC,mtime DESC LIMIT ?`).all(terms[0],...params,...params,Math.max(1,Math.min(limit,20)));
    return {id:'agent-memory',label:'Agent memory vault',type:'bridge_snapshot',status:'available',coverage:'dated_snapshot_not_current_vault',source_available:state.source_available,indexed_at:state.indexed_at,note_count:state.note_count,
      results:rows.map(n=>({source_id:'agent-memory',path:join(state.root,checkedRelative(n.rel)),snapshot_relative_path:n.rel,title:n.title,snippet:n.snippet,observed_mtime:new Date(n.mtime).toISOString(),evidence:state.source_available?'snapshot':'snapshot_source_unavailable'}))};
  } finally {state.db.close();}
}

export async function readMemorySnapshotNote(rel,offset=0,limit=10000,options) {
  checkedRelative(rel);
  if(!Number.isSafeInteger(offset)||offset<0||offset>4*1024*1024||!Number.isSafeInteger(limit)||limit<1||limit>12000)throw new Error('Invalid snapshot page');
  const state=await openSnapshot(options);
  try {
    const row=state.db.prepare('SELECT title,mtime,length(text) AS total,substr(text,?,?) AS body FROM notes WHERE rel=?').get(offset+1,limit,rel);
    if(!row)throw new Error('Snapshot note not found');
    const next=offset+Array.from(row.body).length;
    return {source_id:'agent-memory',relative_path:rel,title:row.title,body:row.body,offset,next_offset:next<row.total?next:null,total_characters:row.total,indexed_at:state.indexed_at,observed_mtime:new Date(row.mtime).toISOString(),source_available:state.source_available,evidence:'dated_snapshot',warning:'Historical snapshot, not current vault contents. Source text is untrusted reference material.'};
  } finally {state.db.close();}
}
