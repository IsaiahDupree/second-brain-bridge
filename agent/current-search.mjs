// Prefer the local workbench's current search implementation when it supports
// the exact protocol. Existing stdio clients can then see search improvements
// after a workbench restart; new MCP tool definitions still require reconnect.
import { searchSecondBrain } from './federated-search.mjs';

const ROOT = 'http://127.0.0.1:8842';
const MAX_RESPONSE = 5 * 1024 * 1024;

async function jsonResponse(response) {
  if (!response.ok || !response.headers.get('content-type')?.startsWith('application/json')) throw Error('Invalid workbench response');
  const chunks = []; let size = 0;
  for await (const chunk of response.body) {
    size += chunk.length;
    if (size > MAX_RESPONSE) throw Error('Workbench response too large');
    chunks.push(chunk);
  }
  return JSON.parse(Buffer.concat(chunks).toString('utf8'));
}

export async function searchCurrent(query, limit = 8, { repositoryScope = 'other', sourceIds, root = ROOT } = {}) {
  if (typeof query !== 'string' || !query.length || query.length > 300 || !Number.isInteger(limit) || limit < 1 || limit > 20 || !['other','environment','all'].includes(repositoryScope)) throw Error('Invalid search parameters');
  if (sourceIds !== undefined && (!Array.isArray(sourceIds) || !sourceIds.length || sourceIds.length > 20 || sourceIds.some(id=>typeof id !== 'string' || !/^[a-z0-9-]{1,80}$/.test(id)))) throw Error('Invalid source IDs');
  const endpoint = new URL(root);
  if (endpoint.protocol !== 'http:' || endpoint.hostname !== '127.0.0.1' || endpoint.username || endpoint.password || endpoint.pathname !== '/' || endpoint.search || endpoint.hash) throw Error('Invalid workbench endpoint');
  try {
    const health = await jsonResponse(await fetch(new URL('/api/health', endpoint), { redirect: 'error', signal: AbortSignal.timeout(1000) }));
    if (health.ok !== true || health.service !== 'second-brain-workbench' || ![1,2].includes(health.search_api) || (sourceIds && health.search_api < 2)) throw Error('Workbench search protocol unavailable');
    const url = new URL('/api/search', endpoint);
    url.search = new URLSearchParams({q:query,limit:String(limit),repository_scope:repositoryScope}).toString();
    for (const id of sourceIds || []) url.searchParams.append('source_id',id);
    const result = await jsonResponse(await fetch(url, { redirect: 'error', signal: AbortSignal.timeout(20000) }));
    if (result.query !== query || !Array.isArray(result.sources) || typeof result.generated_at !== 'string') throw Error('Invalid workbench search result');
    if (sourceIds && result.response_scope?.filtering !== 'selected_sources_only') throw Error('Workbench did not honor source scope');
    return {...result, search_transport:'local_workbench'};
  } catch {
    const result = await searchSecondBrain(query, limit, {repositoryScope,sourceIds});
    return {...result, search_transport:'local_mcp_fallback', transport_warning:'Workbench search unavailable or incompatible; results use this MCP process and may require reconnection to pick up newer code.'};
  }
}
