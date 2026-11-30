// Append-only human/agent assessment. Evidence hashes attest to file identity,
// not factual truth; a review never edits a candidate or promotes a rule.
import { createHash } from 'node:crypto';
import { lstat, mkdir, readdir, readFile } from 'node:fs/promises';
import { isAbsolute, join } from 'node:path';
import { defaultLearningRoot, getLearning } from './learning-store.mjs';
import { createRecord } from './atomic-record.mjs';

const idPattern = /^[a-f0-9]{24}$/;
async function evidenceFingerprint(path) {
  if (typeof path !== 'string' || !isAbsolute(path)) throw new Error('Review evidence must be an absolute local file path');
  const info = await lstat(path);
  if (!info.isFile() || info.isSymbolicLink() || info.size > 2 * 1024 * 1024) throw new Error('Review evidence must be a regular non-symlink file no larger than 2 MiB');
  const bytes = await readFile(path), after = await lstat(path);
  if (after.mtimeMs !== info.mtimeMs || after.size !== info.size) throw new Error('Evidence changed while reading');
  return { path, bytes: info.size, sha256: createHash('sha256').update(bytes).digest('hex') };
}

export async function reviewLearning(input, root = defaultLearningRoot()) {
  if (!input || !idPattern.test(input.candidate_id || '')) throw new Error('Invalid candidate id');
  if (!['supported', 'needs_recheck', 'rejected'].includes(input.disposition)) throw new Error('Invalid disposition');
  for (const [key, max] of [['reviewer', 80], ['rationale', 4000]]) if (typeof input[key] !== 'string' || !input[key].trim() || input[key].length > max) throw new Error(`Invalid ${key}`);
  const candidate = await getLearning(input.candidate_id, root);
  if (!Array.isArray(input.evidence) || input.evidence.length < 1 || input.evidence.length > 5 || input.evidence.some(path => !candidate.evidence.includes(path))) throw new Error('Review evidence must refer to the candidate evidence');
  const evidence = [];
  for (const path of [...new Set(input.evidence)]) evidence.push(await evidenceFingerprint(path));
  const body = { candidate_id: candidate.id, disposition: input.disposition, reviewer: input.reviewer.trim(), rationale: input.rationale.trim(), evidence };
  const id = createHash('sha256').update(JSON.stringify(body)).digest('hex').slice(0, 24);
  const rootPath = candidate.path.slice(0, candidate.path.lastIndexOf('/'));
  const directory = join(rootPath, '.reviews');
  try { await mkdir(directory, { mode: 0o700 }); } catch (error) { if (error.code !== 'EEXIST') throw error; }
  const info = await lstat(directory);
  if (!info.isDirectory() || info.isSymbolicLink()) throw new Error('Unsafe review directory');
  const path = join(directory, `${id}.json`), record = { id, reviewed_at: new Date().toISOString(), ...body };
  if (!await createRecord(path, JSON.stringify(record, null, 2) + '\n')) return { ...(await readReview(path)), duplicate: true };
  return { ...record, path, duplicate: false };
}

export function parseReviewRecord(content) {
  const record = JSON.parse(content);
  const { id, reviewed_at, candidate_id, disposition, reviewer, rationale, evidence } = record;
  const expected = createHash('sha256').update(JSON.stringify({ candidate_id, disposition, reviewer, rationale, evidence })).digest('hex').slice(0, 24);
  if (!idPattern.test(id || '') || id !== expected || !reviewed_at || !idPattern.test(candidate_id || '')) throw new Error('Review integrity check failed');
  return record;
}

async function readReview(path) {
  const info = await lstat(path);
  if (!info.isFile() || info.isSymbolicLink() || info.size > 16384) throw new Error('Invalid review file');
  const record=parseReviewRecord(await readFile(path,'utf8'));
  if(!path.endsWith('/'+record.id+'.json'))throw new Error('Review filename mismatch');
  return { ...record, path };
}

export async function listReviews(candidateId, root = defaultLearningRoot()) {
  const candidate = await getLearning(candidateId, root), directory = join(candidate.path.slice(0, candidate.path.lastIndexOf('/')), '.reviews');
  let names;
  try {
    const info = await lstat(directory);
    if (!info.isDirectory() || info.isSymbolicLink()) throw new Error('Unsafe review directory');
    names = await readdir(directory);
  } catch (error) { if (error.code === 'ENOENT') return []; throw error; }
  const entries = names.filter(name => /^[a-f0-9]{24}\.json$/.test(name));
  if (entries.length > 1000) throw new Error('Review directory exceeds bounded local read');
  const out = [];
  for (const name of entries) {
    const review = await readReview(join(directory, name));
    if (review.candidate_id !== candidateId) continue;
    const checks = [];
    for (const entry of review.evidence) {
      try { checks.push({ path: entry.path, matches: (await evidenceFingerprint(entry.path)).sha256 === entry.sha256 }); }
      catch { checks.push({ path: entry.path, matches: false }); }
    }
    out.push({ ...review, current_evidence: checks, note: 'Reviewer assessment; matching evidence hashes do not prove the claim.' });
  }
  return out.sort((a, b) => b.reviewed_at.localeCompare(a.reviewed_at));
}
