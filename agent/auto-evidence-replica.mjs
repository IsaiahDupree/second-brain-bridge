import {replicatePendingEvidence} from './evidence-replica.mjs';

export function startEvidenceReplication({intervalMs=300000}={}) {
  if(!Number.isSafeInteger(intervalMs)||intervalMs<1000)throw new Error('Invalid replication interval');
  let stopped=false,inflight=null;
  const state={last_attempt_at:null,last_result:null,last_error:null};
  const run=()=>{
    if(stopped)return Promise.resolve(null);
    if(inflight)return inflight;
    state.last_attempt_at=new Date().toISOString();
    inflight=replicatePendingEvidence().then(result=>{state.last_result=result;state.last_error=null;if(result.pending>0&&!stopped){const next=setTimeout(()=>{void run()},1000);next.unref()}return result})
      .catch(error=>{state.last_result=null;state.last_error=error.code||'replication_failed';return null})
      .finally(()=>{inflight=null});
    return inflight;
  };
  const timer=setInterval(()=>{void run()},intervalMs);timer.unref();void run();
  return {trigger:run,status:()=>({...state}),close:()=>{stopped=true;clearInterval(timer)}};
}
