// Use the current loopback reader when available, keeping a bounded local
// fallback for clients that outlive a workbench restart.
import {getEngineeringPdfPage} from './federated-search.mjs';

const ROOT='http://127.0.0.1:8842';
async function json(response){
  if(!response.ok||!response.headers.get('content-type')?.startsWith('application/json'))throw Error('Invalid workbench response');
  const chunks=[];let size=0;
  for await(const chunk of response.body){size+=chunk.length;if(size>256*1024)throw Error('Workbench response too large');chunks.push(chunk)}
  return JSON.parse(Buffer.concat(chunks).toString('utf8'));
}

export async function readCurrentEngineeringPage(id,offset=0,limit=10000,{root=ROOT}={}){
  if(typeof id!=='string'||!/^[a-f0-9]{64}-p\d{4}$/.test(id)||!Number.isSafeInteger(offset)||offset<0||offset>4194304||!Number.isSafeInteger(limit)||limit<1||limit>12000)throw Error('Invalid PDF page parameters');
  const endpoint=new URL(root);
  if(endpoint.protocol!=='http:'||endpoint.hostname!=='127.0.0.1'||endpoint.username||endpoint.password||endpoint.pathname!=='/'||endpoint.search||endpoint.hash)throw Error('Invalid workbench endpoint');
  try{
    const health=await json(await fetch(new URL('/api/health',endpoint),{redirect:'error',signal:AbortSignal.timeout(1000)}));
    if(health.ok!==true||health.service!=='second-brain-workbench'||health.engineering_page_api!==1)throw Error('Workbench page protocol unavailable');
    const url=new URL('/api/engineering-pdf-page',endpoint);url.search=new URLSearchParams({id,offset:String(offset),limit:String(limit)}).toString();
    const result=await json(await fetch(url,{redirect:'error',signal:AbortSignal.timeout(30000)}));
    if(result.id!==id||result.offset!==offset||typeof result.body!=='string'||Array.from(result.body).length>limit||!(result.next_offset===null||(Number.isSafeInteger(result.next_offset)&&result.next_offset>offset)))throw Error('Invalid workbench page result');
    return {...result,reader_transport:'local_workbench'};
  }catch{
    const result=await getEngineeringPdfPage(id,offset,limit);
    return {...result,reader_transport:'local_mcp_fallback',transport_warning:'Workbench page reader unavailable or incompatible; this MCP process may need reconnection for newer sources.'};
  }
}
