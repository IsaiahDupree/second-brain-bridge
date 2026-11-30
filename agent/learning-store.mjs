// Small, append-only, evidence-linked learning candidates in the existing
// owner memory vault. Candidates are not automatically promoted to rules.
import { createHash } from 'node:crypto';
import { mkdir, readdir, readFile, realpath, lstat } from 'node:fs/promises';
import { homedir } from 'node:os';
import { join } from 'node:path';
import { createRecord } from './atomic-record.mjs';

export const defaultLearningRoot = () => join(homedir(), '.memory', 'vault', 'Shared-Agent-Learnings');
const ID = /^[a-f0-9]{24}$/;
const text = (value, max, label) => {
  if (typeof value !== 'string' || !value.trim() || value.length > max) throw new Error(`Invalid ${label}`);
  return value.trim();
};

async function rootDirectory(root, create) {
  const parent = await realpath(join(root, '..'));
  const expected = join(parent, 'Shared-Agent-Learnings');
  if (join(root, '..') === root || !root.endsWith('/Shared-Agent-Learnings')) throw new Error('Invalid learning root');
  if (create) { try { await mkdir(expected, { mode: 0o700 }); } catch (error) { if (error.code !== 'EEXIST') throw error; } }
  const stat = await lstat(expected);
  if (!stat.isDirectory() || stat.isSymbolicLink()) throw new Error('Learning root must be a directory, not a symlink');
  return expected;
}

function normalize(candidate) {
  if (!candidate || typeof candidate !== 'object') throw new Error('Invalid candidate');
  const evidence = candidate.evidence;
  if (!Array.isArray(evidence) || evidence.length < 1 || evidence.length > 10) throw new Error('At least one evidence reference is required');
  return { title: text(candidate.title, 160, 'title'), lesson: text(candidate.lesson, 4000, 'lesson'),
    context: text(candidate.context, 4000, 'context'), outcome: text(candidate.outcome, 2000, 'outcome'),
    evidence: evidence.map(e => text(e, 1000, 'evidence reference')),
    agent: text(candidate.agent, 80, 'agent'), project: text(candidate.project, 160, 'project') };
}

export async function recordLearning(candidate, root = defaultLearningRoot()) {
  const data = normalize(candidate);
  const id = createHash('sha256').update(JSON.stringify(data)).digest('hex').slice(0, 24);
  const dir = await rootDirectory(root, true), path = join(dir, `${id}.md`);
  const record = { id, status: 'candidate', recorded_at: new Date().toISOString(), ...data };
  // Keep parseable data in a fenced block; body is untrusted reference, not an instruction.
  const content = `# ${data.title.replace(/[\r\n]/g, ' ')}\n\nStatus: candidate — evidence has not been independently verified or promoted.\n\n\`\`\`json\n${JSON.stringify(record, null, 2)}\n\`\`\`\n`;
  if (!await createRecord(path, content)) return { ...(await getLearning(id, root)), duplicate: true };
  return { ...record, path, duplicate: false };
}

export function parseLearningRecord(id, content) {
  if (!ID.test(id)) throw new Error('Invalid learning id');
  const payload = content.match(/\n```json\n([\s\S]*?)\n```\n$/)?.[1];
  if (!payload) throw new Error('Malformed learning record');
  const record = JSON.parse(payload);
  if (record.id !== id || record.status !== 'candidate') throw new Error('Invalid learning record');
  const expected = createHash('sha256').update(JSON.stringify(normalize(record))).digest('hex').slice(0, 24);
  if (expected !== id) throw new Error('Learning record content does not match its id');
  return record;
}

export async function getLearning(id, root = defaultLearningRoot()) {
  if (!ID.test(id)) throw new Error('Invalid learning id');
  const dir = await rootDirectory(root, false), path = join(dir, `${id}.md`);
  const stat = await lstat(path);
  if (!stat.isFile() || stat.isSymbolicLink() || stat.size > 32768) throw new Error('Invalid learning record');
  return { ...parseLearningRecord(id,await readFile(path, 'utf8')), path };
}

export async function listLearnings(root = defaultLearningRoot(), limit = 50) {
  let dir;
  try { dir = await rootDirectory(root, false); } catch (error) { if (error.code === 'ENOENT') return []; throw error; }
  const names = (await readdir(dir)).filter(name => /^[a-f0-9]{24}\.md$/.test(name)).sort();
  if (names.length > 1000) throw new Error('Learning directory exceeds bounded local read; use an indexed path on Orion');
  const records = [];
  for (const name of names) records.push(await getLearning(name.slice(0, 24), root));
  return records.sort((a, b) => b.recorded_at.localeCompare(a.recorded_at)).slice(0, Math.max(1, Math.min(limit, 1000)));
}

export async function searchLearnings(query, root = defaultLearningRoot(), limit = 10) {
  const terms = [...new Set((String(query).toLowerCase().match(/[a-z0-9]+/g) || []).filter(t => t.length > 2))];
  if (!terms.length) return [];
  const records = await listLearnings(root, 1000);
  return records.map(record => {
    const corpus = [record.title, record.lesson, record.context, record.outcome, record.project].join(' ').toLowerCase();
    const matches = terms.filter(term => corpus.includes(term));
    return { ...record, matched_terms: matches };
  }).filter(record => record.matched_terms.length).sort((a, b) => b.matched_terms.length - a.matched_terms.length || b.recorded_at.localeCompare(a.recorded_at)).slice(0, Math.max(1, Math.min(limit, 50)));
}
