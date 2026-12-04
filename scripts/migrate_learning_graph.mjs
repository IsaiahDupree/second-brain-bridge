// Run only during a bounded workbench maintenance window; no service changes.
import { connect } from 'node:net';
import { migrateLegacyProjection } from '../agent/learning-graph.mjs';

await new Promise((resolve,reject)=>{
  const socket=connect({host:'127.0.0.1',port:8842});
  socket.setTimeout(1500);
  socket.once('connect',()=>{socket.destroy();reject(new Error('Stop the workbench projection scheduler before migration'))});
  socket.once('timeout',()=>{socket.destroy();reject(new Error('Could not establish workbench listener state'))});
  socket.once('error',error=>{if(error.code==='ECONNREFUSED')resolve();else reject(error)});
});
console.log(JSON.stringify(await migrateLegacyProjection()));
