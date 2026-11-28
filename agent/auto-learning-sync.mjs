// Lightweight, task-scoped sync of already-recorded candidates when a volume returns.
// Watch notifications are advisory; a bounded periodic retry handles missed events.
import { watch } from 'node:fs';
import { syncLearningOutbox } from './learning-access.mjs';

export function startLearningSync({watchPath='/Volumes', intervalMs=300000, debounceMs=1000, options={}}={}) {
  if (!Number.isInteger(intervalMs) || intervalMs < 1000 || !Number.isInteger(debounceMs) || debounceMs < 0) throw new Error('Invalid sync interval');
  let stopped=false, running=false, pending=false, deferred=null;
  const state={last_attempt_at:null,last_result:null,last_error:null,watching:false};
  const schedule=()=>{
    if(stopped)return;
    if(deferred)clearTimeout(deferred);
    deferred=setTimeout(()=>{deferred=null;void run()},debounceMs);
    deferred.unref();
  };
  const run=async()=>{
    if(stopped)return;
    if(running){pending=true;return}
    running=true;state.last_attempt_at=new Date().toISOString();
    try {
      const result=await syncLearningOutbox(options);
      state.last_result=result;state.last_error=null;
      if(result.vault_available && result.remaining>0)pending=true;
    } catch(error) {
      state.last_result=null;state.last_error=error.code || 'sync_failed';
    } finally {
      running=false;
      if(pending && !stopped){pending=false;schedule()}
    }
  };
  let watcher;
  try {
    watcher=watch(watchPath, schedule);
    state.watching=true;
    watcher.on('error',()=>{state.watching=false;watcher.close()});
  } catch { state.watching=false; }
  const timer=setInterval(()=>{void run()},intervalMs);timer.unref();
  void run();
  return {status:()=>({...state}),close:()=>{stopped=true;clearInterval(timer);if(deferred)clearTimeout(deferred);watcher?.close()}};
}
