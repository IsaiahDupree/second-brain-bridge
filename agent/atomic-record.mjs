import { randomUUID } from 'node:crypto';
import { link, open, unlink } from 'node:fs/promises';
import { dirname, join } from 'node:path';

// Stage fully, then publish without overwrite. Readers never see partial data.
export async function createRecord(path, content) {
  const temporary = join(dirname(path), `.staged-${randomUUID()}`);
  let file;
  try {
    file = await open(temporary, 'wx', 0o600);
    await file.writeFile(content); await file.sync(); await file.close(); file = undefined;
    try { await link(temporary, path); return true; }
    catch (error) { if (error.code === 'EEXIST') return false; throw error; }
  } finally {
    if (file) await file.close();
    try { await unlink(temporary); } catch (error) { if (error.code !== 'ENOENT') throw error; }
  }
}
