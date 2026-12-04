import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,mkdir,readFile,readdir,rm,writeFile,symlink} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {recordLearning} from './learning-store.mjs';
import {projectLearnings,startLearningGraph,learningGraphPlan,migrateLegacyProjection} from './learning-graph.mjs';
import {listSharedLearnings} from './learning-access.mjs';

test('learning projection links real candidate records by project without overwriting edits',async()=>{
  const dir=await mkdtemp(join(tmpdir(),'learning-graph-'));
  try{
    const vault=join(dir,'vault'),root=join(dir,'Shared-Agent-Learnings');await mkdir(vault,{mode:0o700});await mkdir(join(vault,'Second Brain Projection'),{mode:0o700});
    const record=await recordLearning({title:'Learn [[unsafe link]]',lesson:'A real observation',context:'Context',outcome:'Outcome',evidence:['source'],agent:'Test',project:'Project A'},root);
    const second=await recordLearning({title:'Another learning',lesson:'Another observation',context:'Context',outcome:'Outcome',evidence:['source'],agent:'Test',project:'Project A'},root);
    const options={vault,learningOptions:{learningRoot:root}},result=await projectLearnings(options);
    assert.equal(result.candidates,2);assert.equal(result.projects,1);assert.equal(result.created,5);
    const generated=join(vault,'Second Brain Projection','Shared Agent Learnings');
    const names=await readdir(join(generated,'Candidates'));
    const one=join(generated,'Candidates',names.find(name=>name.includes(record.id.slice(0,8)))),text=await readFile(one,'utf8');
    assert.match(text,new RegExp('\\?learning='+record.id));assert.doesNotMatch(text,/\[\[unsafe link\]\]/);
    assert.equal((await readdir(join(generated,'Projects'))).length,1);
    assert.equal((await projectLearnings(options)).created,0);
    await writeFile(one,'Owner edit\n');
    await assert.rejects(()=>projectLearnings(options),/conflicts with existing content/);
    assert.equal(await readFile(one,'utf8'),'Owner edit\n');
    assert.match(await readFile(join(generated,'Candidates',names.find(name=>name.includes(second.id.slice(0,8)))),'utf8'),/Another learning/);
  }finally{await rm(dir,{recursive:true,force:true})}
});

test('learning projection rejects symlinked destination',async()=>{
  const dir=await mkdtemp(join(tmpdir(),'learning-graph-link-'));
  try{
    const vault=join(dir,'vault'),other=join(dir,'other');await mkdir(vault,{mode:0o700});await mkdir(other,{mode:0o700});
    await mkdir(join(vault,'Second Brain Projection'),{mode:0o700});
    await symlink(other,join(vault,'Second Brain Projection','Shared Agent Learnings'));
    await assert.rejects(()=>projectLearnings({vault}),/Unsafe projection directory/);
    assert.deepEqual(await readdir(other),[]);
  }finally{await rm(dir,{recursive:true,force:true})}
});

test('periodic projection picks up a newly saved learning',async()=>{
  const dir=await mkdtemp(join(tmpdir(),'learning-graph-watch-'));let service;
  try{
    const vault=join(dir,'vault'),root=join(dir,'Shared-Agent-Learnings');await mkdir(vault,{mode:0o700});await mkdir(join(vault,'Second Brain Projection'),{mode:0o700});
    service=startLearningGraph({intervalMs:1000,options:{vault,learningOptions:{learningRoot:root}}});
    await service.trigger();
    const saved=await recordLearning({title:'New learning',lesson:'Later observation',context:'Context',outcome:'Observed',evidence:['source'],agent:'Test',project:'New Project'},root);
    let found=false;
    const folder=join(vault,'Second Brain Projection','Shared Agent Learnings','Candidates');
    for(let i=0;i<30&&!found;i++){await new Promise(resolve=>setTimeout(resolve,100));try{const names=await readdir(folder);const name=names.find(n=>n.includes(saved.id.slice(0,8)));found=!!name&&(await readFile(join(folder,name),'utf8')).includes(saved.id)}catch(error){if(error.code!=='ENOENT')throw error}}
    assert.equal(found,true,'new record was not projected on the next interval');
    assert.equal(service.status().last_error,null);
  }finally{service?.close();await rm(dir,{recursive:true,force:true})}
});

test('migration preserves a verified legacy tree and rejects user edits',async()=>{
  const dir=await mkdtemp(join(tmpdir(),'learning-graph-migration-'));
  try{
    const vault=join(dir,'vault'),source=join(dir,'Shared-Agent-Learnings');await mkdir(vault,{mode:0o700});await mkdir(join(vault,'Second Brain Projection'),{mode:0o700});
    await recordLearning({title:'Readable learning',lesson:'Observation',context:'Context',outcome:'Observed',evidence:['source'],agent:'Test',project:'Readable project'},source);
    const root=join(vault,'Second Brain Projection','Shared Agent Learnings');await mkdir(root,{mode:0o700});await mkdir(join(root,'Projects'),{mode:0o700});await mkdir(join(root,'Candidates'),{mode:0o700});
    const state=await listSharedLearnings({learningRoot:source},1000),legacy=learningGraphPlan(state,root,{legacy:true});
    for(const [path,content] of legacy.plan)await writeFile(path,content,{mode:0o600});
    const node=[...legacy.plan.keys()].find(p=>p.includes('/Candidates/'));
    await writeFile(node,'Owner edit\n');
    await assert.rejects(()=>migrateLegacyProjection({vault,learningOptions:{learningRoot:source}}),/modified or unexpected/);
    assert.equal(await readFile(node,'utf8'),'Owner edit\n');
    await writeFile(node,legacy.plan.get(node));
    const migrated=await migrateLegacyProjection({vault,learningOptions:{learningRoot:source}});
    assert.equal(migrated.backup_retained,true);
    assert.equal(await readFile(join(migrated.backup,'Candidates',node.split('/').pop()),'utf8'),legacy.plan.get(node));
    assert.match((await readdir(join(root,'Projects')))[0],/^Project Readable project [0-9a-f]{8}\.md$/);
    assert.match((await readdir(join(root,'Candidates')))[0],/^Learning Readable learning [0-9a-f]{8}\.md$/);
    assert.equal((await projectLearnings({vault,learningOptions:{learningRoot:source}})).created,0);
  }finally{await rm(dir,{recursive:true,force:true})}
});
