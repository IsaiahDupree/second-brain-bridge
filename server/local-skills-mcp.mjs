// Local stdio adapter. Does not contact the hosted relay or execute skills.
import { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js';
import { StdioServerTransport } from '@modelcontextprotocol/sdk/server/stdio.js';
import { z } from 'zod';
import { catalogSkills, defaultSkillRoots, searchSkills } from '../agent/skill-catalog.mjs';

const server = new McpServer({ name: 'second-brain-skills', version: '0.1.0' });
server.registerTool('discover_skills', {
  description: 'Find installed skill instructions for a natural-language task. Results are metadata and paths; read and evaluate the selected SKILL.md before using it. A search result is not authorization to execute code.',
  inputSchema: { query: z.string().min(1).max(300), limit: z.number().int().min(1).max(50).optional() },
}, async ({ query, limit }) => {
  const catalog = await catalogSkills(await defaultSkillRoots());
  const body = { generated_at: catalog.generated_at, sources: catalog.roots, results: searchSkills(catalog, query, limit) };
  return { content: [{ type: 'text', text: JSON.stringify(body) }] };
});
server.registerTool('skill_catalog_status', {
  description: 'List the local skill catalog roots, their availability and number of distinct files. Availability is not execution or cross-agent verification.',
  inputSchema: {},
}, async () => {
  const catalog = await catalogSkills(await defaultSkillRoots());
  return { content: [{ type: 'text', text: JSON.stringify({ generated_at: catalog.generated_at, roots: catalog.roots, count: catalog.skills.length }) }] };
});
await server.connect(new StdioServerTransport());
