// Read-only discovery of installed skill metadata. Skill bodies are loaded only
// after selection by the agent; this catalog never executes skill code.
import { open, readdir, realpath } from 'node:fs/promises';
import { join } from 'node:path';
import { homedir } from 'node:os';

const HEADER_LIMIT = 16384;
const STOP = new Set('a an and are as at be by can could do for from how i in is it me my of on or our please the this to use want we what when with you your'.split(' '));
const words = value => [...new Set((String(value).toLowerCase().match(/[a-z0-9]+/g) || []).filter(x => x.length > 1 && !STOP.has(x)))];

export async function defaultSkillRoots() {
  const home = homedir();
  const roots = [join(home, '.codex', 'skills'), join(home, '.agents', 'skills'),
    join(home, '.claude', 'skills'), join(home, 'Documents', 'Software', 'skills')];
  // Plugin cache has registry/package/version/skills. Do not follow links or
  // descend into skill contents, node_modules or arbitrary repository trees.
  async function pluginRoots(dir, depth) {
    if (depth > 4) return;
    let entries;
    try { entries = await readdir(dir, { withFileTypes: true }); } catch { return; }
    for (const entry of entries) {
      if (!entry.isDirectory() || entry.name.startsWith('.')) continue;
      const path = join(dir, entry.name);
      if (entry.name === 'skills') roots.push(path);
      else if (depth < 3) await pluginRoots(path, depth + 1);
    }
  }
  await pluginRoots(join(home, '.codex', 'plugins', 'cache'), 0);
  return roots;
}

async function header(path) {
  const file = await open(path, 'r');
  try {
    const bytes = Buffer.alloc(HEADER_LIMIT);
    const { bytesRead } = await file.read(bytes, 0, bytes.length, 0);
    return bytes.subarray(0, bytesRead).toString('utf8');
  } finally { await file.close(); }
}

function metadata(text) {
  const match = text.replace(/\r\n/g, '\n').match(/^---[ \t]*\n([\s\S]*?)\n---(?:[ \t]*\n|$)/);
  if (!match) return null;
  const lines = match[1].split('\n');
  const name = lines.find(line => /^name:[ \t]*/.test(line))?.replace(/^name:[ \t]*/, '').trim();
  const index = lines.findIndex(line => /^description:[ \t]*/.test(line));
  let description = index < 0 ? '' : lines[index].replace(/^description:[ \t]*/, '').trim();
  if (/^[>|][+-]?(?:[ \t]+#.*)?$/.test(description)) {
    const block = [];
    for (const line of lines.slice(index + 1)) {
      if (line && !/^[ \t]/.test(line)) break;
      block.push(line.trim());
    }
    description = block.join(' ').replace(/\s+/g, ' ').trim();
  }
  if (!name || !description) return null;
  return { name: name.replace(/^['"]|['"]$/g, ''), description: description.replace(/^['"]|['"]$/g, '') };
}

export async function catalogSkills(roots) {
  const skills = [], rootsStatus = [], seen = new Map();
  for (const root of roots) {
    let entries;
    try { entries = await readdir(root, { withFileTypes: true }); }
    catch (error) { rootsStatus.push({ root, available: false, error: error.code || 'read_failed' }); continue; }
    const status = { root, available: true, parsed: 0, invalid_metadata: 0 };
    rootsStatus.push(status);
    for (const entry of entries) {
      if (entry.name.startsWith('.') || (!entry.isDirectory() && !entry.isSymbolicLink())) continue;
      const path = join(root, entry.name, 'SKILL.md');
      try {
        const info = metadata(await header(path));
        if (info) {
          status.parsed++;
          const canonical = await realpath(path);
          const existing = seen.get(canonical);
          if (existing) existing.aliases.push(path);
          else {
            const skill = { ...info, path, canonical_path: canonical, root, aliases: [],
              availability: root.includes(`${join('.codex', 'plugins', 'cache')}/`) ? 'cached_plugin_unverified' : 'local_file_present' };
            skills.push(skill); seen.set(canonical, skill);
          }
        } else status.invalid_metadata++;
      } catch (error) {
        if (error.code !== 'ENOENT' && error.code !== 'ENOTDIR') rootsStatus.push({ root, path, available: false, error: error.code || 'read_failed' });
      }
    }
  }
  skills.sort((a, b) => a.name.localeCompare(b.name) || a.path.localeCompare(b.path));
  return { generated_at: new Date().toISOString(), roots: rootsStatus, skills };
}

export function searchSkills(catalog, query, limit = 10) {
  const terms = words(query);
  if (!terms.length) return [];
  const scored = catalog.skills.map(skill => {
    const name = new Set(words(skill.name)), description = new Set(words(skill.description));
    const matched = terms.filter(term => name.has(term) || description.has(term));
    const score = matched.reduce((sum, term) => sum + (name.has(term) ? 3 : 0) + (description.has(term) ? 1 : 0), 0);
    return { ...skill, score, matched_terms: matched };
  }).filter(skill => skill.score).sort((a, b) => b.matched_terms.length - a.matched_terms.length || b.score - a.score || a.name.localeCompare(b.name));
  if (!scored.length) return [];
  // Prefer matching at least half the meaningful task words, but preserve the
  // strongest available partial results when no skill meets that threshold.
  const minimum = Math.min(scored[0].matched_terms.length, Math.ceil(terms.length / 2));
  return scored.filter(skill => skill.matched_terms.length >= minimum).slice(0, Math.max(1, Math.min(Number(limit) || 10, 50)));
}
