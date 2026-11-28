import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { chmod, mkdir, mkdtemp, rm, symlink } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { DatabaseSync } from 'node:sqlite';
import { memorySnapshotStatus, searchMemorySnapshot, readMemorySnapshotNote } from './memory-snapshot.mjs';

test('an offline source retains searchable dated snapshot with bounded note reading',async()=>{
  const dir=await mkdtemp(join(tmpdir(),'offline-memory-'));
  try {
    const cache=join(dir,'cache'),source=join(dir,'vault'),target=join(dir,'unmounted','memory');
    await mkdir(cache,{mode:0o700});await symlink(target,source);
    const dbPath=join(cache,createHash('sha256').update(target).digest('hex').slice(0,20)+'.sqlite');
    const db=new DatabaseSync(dbPath);
    db.exec('CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT);CREATE TABLE notes(rel TEXT PRIMARY KEY,title TEXT,text TEXT,mtime REAL,size INTEGER)');
    db.prepare('INSERT INTO metadata VALUES (?,?)').run('indexed_at','2026-11-23T00:04:01.239Z');
    const body='Pump design evidence 🧠 is dated and useful.';
    db.prepare('INSERT INTO notes VALUES (?,?,?,?,?)').run('Design/Pump.md','Pump',body,Date.UTC(2026,10,22),Buffer.byteLength(body));db.close();await chmod(dbPath,0o600);
    const options={sourcePath:source,cacheDir:cache};
    const status=await memorySnapshotStatus(options);assert.equal(status.source_available,false);assert.equal(status.notes,1);
    const found=await searchMemorySnapshot(['pump'],8,options);assert.equal(found.source_available,false);assert.equal(found.results[0].snapshot_relative_path,'Design/Pump.md');
    let offset=0,joined='';while(offset!==null){const page=await readMemorySnapshotNote('Design/Pump.md',offset,7,options);joined+=page.body;offset=page.next_offset;assert.equal(page.source_available,false)}
    assert.equal(joined,body);
    await assert.rejects(()=>readMemorySnapshotNote('../outside.md',0,10,options),/Invalid/);
    await assert.rejects(()=>readMemorySnapshotNote('Design/Missing.md',0,10,options),/not found/);
    await chmod(dbPath,0o644);await assert.rejects(()=>memorySnapshotStatus(options),/Unsafe/);
  } finally {await rm(dir,{recursive:true,force:true})}
});
