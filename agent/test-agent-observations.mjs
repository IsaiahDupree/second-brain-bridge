import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp, rm, chmod, symlink} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {agentObservations,recordAgentObservation} from './agent-observations.mjs';

test('observations retain dates and do not infer other agent access',async()=>{
  const parent=await mkdtemp(join(tmpdir(),'brain-observation-')),root=join(parent,'observations');
  try{
    assert.ok((await agentObservations({root})).every(a=>a.state==='unverified'));
    const observed=await recordAgentObservation('codex_local_recall',{root});
    await recordAgentObservation('chatgpt_connector_offline',{root});
    const results=await agentObservations({root});
    assert.equal(results[0].state,'observed');assert.equal(results[0].observed_at,observed.observed_at);
    assert.equal(results[1].state,'offline');assert.equal(results[2].state,'unverified');assert.equal(results[3].state,'unverified');
    await recordAgentObservation('claude_code_local_mcp_learning_20261129',{root});
    const updated=await agentObservations({root});
    assert.equal(updated[2].state,'observed');assert.match(updated[2].detail,/November 29/);assert.equal(updated[3].state,'unverified');
    await recordAgentObservation('chatgpt_connector_internal_error_20261204',{root});
    await recordAgentObservation('claude_code_local_mcp_recall_20261204',{root});
    const current=await agentObservations({root});
    assert.equal(current[1].state,'error');assert.match(current[1].detail,/cause.*unverified/);
    assert.equal(current[2].state,'observed');assert.match(current[2].detail,/freshness was wrong/);
    await assert.rejects(recordAgentObservation('arbitrary_success',{root}));
    await chmod(root,0o755);await assert.rejects(agentObservations({root}));
  }finally{await rm(parent,{recursive:true,force:true})}
});

test('observation directory cannot be a symlink',async()=>{
  const parent=await mkdtemp(join(tmpdir(),'brain-observation-')),root=join(parent,'link');
  try{await symlink(parent,root);await assert.rejects(agentObservations({root}));}
  finally{await rm(parent,{recursive:true,force:true})}
});
