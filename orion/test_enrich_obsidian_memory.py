import hashlib,io,json,sqlite3,subprocess,sys,tarfile,tempfile,unittest
from pathlib import Path
from enrich_obsidian_memory import build
from extract_vault_stage import extract
from prepare_memory_projection_builder import prepare


class MemoryProjectionTests(unittest.TestCase):
    def test_snapshot_links_are_resolved_without_copying_note_bodies(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();base=root/'base.tar';dbpath=root/'memory.sqlite'
            with tarfile.open(base,'w') as archive:
                data=b'# Existing projection\n';info=tarfile.TarInfo('Second Brain Projection.md');info.size=len(data);archive.addfile(info,io.BytesIO(data))
            db=sqlite3.connect(dbpath)
            db.executescript('CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT);CREATE TABLE notes(rel TEXT PRIMARY KEY,title TEXT,text TEXT,mtime REAL,size INTEGER);')
            db.execute('INSERT INTO metadata VALUES (?,?)',('indexed_at','2026-11-23T00:04:01.239Z'))
            rows=[('Work/Origin.md','Origin','[[Unique Topic#section|Alias]] [[Common Topic]] [[FolderA/Common Topic]] [[Missing Topic]] private-body-sentinel'),('Work/Unique Topic.md','Unique Topic','no links'),('FolderA/Common Topic.md','Common Topic','no links'),('FolderB/Common Topic.md','Common Topic','no links')]
            for rel,title,text in rows:db.execute('INSERT INTO notes VALUES (?,?,?,?,?)',(rel,title,text,0,len(text)))
            db.commit();db.close()
            pin=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
            out=root/'memory.tar.gz';result=build(base,dbpath,out,pin(base),pin(dbpath));counts=result['counts']
            self.assertEqual(counts['memory_nodes'],4);self.assertEqual(counts['resolved_unique_edges'],2)
            self.assertEqual(counts['ambiguous_link_occurrences'],1);self.assertEqual(counts['unresolved_link_occurrences'],1)
            with tarfile.open(out,'r:gz') as archive:
                values={x.name:archive.extractfile(x).read().decode() for x in archive}
            joined='\n'.join(values.values())
            self.assertNotIn('private-body-sentinel',joined)
            self.assertIn('/?memory=Work%2FOrigin.md',joined)
            self.assertIn('not verified semantic claims',joined)
            origin=next(body for name,body in values.items() if name.startswith('Second Brain Projection/Memory Snapshot/Notes/Memory Origin '))
            self.assertIn('Memory Unique Topic',origin);self.assertIn('Memory Common Topic',origin)
            target=root/'extract';staged=extract(out,target,result['archive_sha256'])
            self.assertEqual(staged['staging_manifest_sha256'],result['manifest_sha256'])
            source=root/'source';source.mkdir();(source/'base.tar').write_bytes(base.read_bytes());(source/'memory.sqlite').write_bytes(dbpath.read_bytes())
            pins={'base':pin(base),'memory':pin(dbpath)};bundle=root/'builder.pyz';receipt=prepare(bundle,pins)
            self.assertEqual(receipt['sha256'],prepare(root/'copy.pyz',pins)['sha256'])
            job=root/'job';job.mkdir();jobout=job/'out';jobout.mkdir()
            subprocess.run([sys.executable,str(bundle),'--source',str(source),'--output',str(jobout/'knowledge.sqlite'),'--source-id','obsidian-memory'],check=True,capture_output=True)
            with sqlite3.connect(jobout/'knowledge.sqlite') as indexed:
                self.assertGreater(indexed.execute('SELECT count(*) FROM notes_fts WHERE notes_fts MATCH ?',('origin',)).fetchone()[0],0)
            self.assertEqual(json.loads((jobout/'projection-coverage.json').read_text())['projection']['counts']['memory_nodes'],4)
            with self.assertRaisesRegex(ValueError,'hash mismatch'):build(base,dbpath,root/'bad.tar.gz','0'*64,pin(dbpath))


if __name__=='__main__':unittest.main()
