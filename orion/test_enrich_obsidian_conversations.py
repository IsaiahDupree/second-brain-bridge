import hashlib
import io
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import unittest

from build_index import build as build_index
from enrich_obsidian_conversations import build
from prepare_conversation_projection_builder import prepare
from prepare_full_projection_builder import prepare as prepare_full


class ConversationProjectionTests(unittest.TestCase):
    def test_real_indexes_create_traceable_nodes_without_copying_conversation_bodies(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve(); base=root/'base.tar'
            with tarfile.open(base,'w') as tar:
                for name,text in [('Second Brain Projection.md','# Main\n'),('Projects/Second Brain Architecture.md','# Topic\n'),('Projects/Unrelated Topic.md','# Other\n')]:
                    data=text.encode();info=tarfile.TarInfo(name);info.size=len(data);tar.addfile(info,io.BytesIO(data))
            cid='01234567-0123-0123-0123-0123456789ab'; sid='0123456789abcdef01234567'
            chat={'conversation_id':cid,'title':'Planning second brain','coverage':'partial'}
            mac={'machine':'mac','source_type':'claude_code_jsonl','source_sha256':'a'*64,'source_relative_path':'project/session.jsonl','session_id':sid,'parts':2}
            ori={'machine':'orion','source_type':'claude_code_jsonl','source_sha256':'b'*64,'source_relative_path':'other/session.jsonl'}
            def source(source_id, notes):
                vault=root/source_id;vault.mkdir()
                for name,metadata,body in notes:
                    (vault/(name+'.md')).write_text('# Session\n\nMetadata: `'+json.dumps(metadata)+'`\n\n'+body)
                target=root/(source_id+'.sqlite');build_index(vault,target,source_id);return target
            chatdb=source('chatgpt-archive',[(cid,chat,'## Message\n\nSecond Brain Architecture private-body-sentinel')])
            macdb=source('claude-code-mac',[(f'mac-{sid}-part-00001',{**mac,'part':1},'## User\n\nSecond Brain Architecture private-body-sentinel'),(f'mac-{sid}-part-00002',{**mac,'part':2},'## Assistant\n\ncontinued text')])
            oriondb=source('claude-code-orion',[(f'orion-{sid}',ori,'## User\n\nUnrelated Topic private-body-sentinel')])
            paths={'base':base,'chat':chatdb,'mac':macdb,'orion':oriondb};hashes={k:hashlib.sha256(v.read_bytes()).hexdigest() for k,v in paths.items()}
            out=root/'projection.tar';receipt=build(base,chatdb,macdb,oriondb,out,hashes)
            self.assertEqual(receipt['counts']['chatgpt'],1)
            self.assertEqual(receipt['counts']['claude_mac_sessions'],1)
            self.assertEqual(receipt['counts']['claude_orion_sessions'],1)
            self.assertEqual(receipt['counts']['claude_parts_combined'],3)
            self.assertEqual(receipt['counts']['exact_name_mentions'],3)
            with tarfile.open(out) as tar:
                contents={x.name:tar.extractfile(x).read().decode() for x in tar}
            joined='\n'.join(contents.values())
            self.assertNotIn('private-body-sentinel',joined)
            self.assertIn('[[Projects/Second Brain Architecture]]',joined)
            self.assertIn('not verified semantic relationships',joined)
            self.assertIn('/?conversation='+cid,joined)
            self.assertIn('/?session=mac-'+sid+'-part-00001',joined)
            self.assertIn('project-folder membership',joined)
            staged=root/'bundle-source';staged.mkdir()
            for key,path in paths.items():
                (staged/(key+('.tar' if key=='base' else '.sqlite'))).write_bytes(path.read_bytes())
            bundle=root/'builder.pyz';prepared=prepare(bundle,hashes)
            self.assertEqual(prepared['sha256'],prepare(root/'builder-copy.pyz',hashes)['sha256'])
            job=root/'job';job.mkdir();jobout=job/'out';jobout.mkdir()
            subprocess.run([sys.executable,str(bundle),'--source',str(staged),'--output',str(jobout/'knowledge.sqlite'),'--source-id','obsidian-conversations'],check=True,capture_output=True)
            with sqlite3.connect(jobout/'knowledge.sqlite') as db:
                self.assertGreater(db.execute('SELECT count(*) FROM notes_fts WHERE notes_fts MATCH ?',('architecture',)).fetchone()[0],0)
            self.assertTrue((jobout/'obsidian-projection.tar').is_file())
            self.assertEqual(json.loads((jobout/'projection-coverage.json').read_text())['projection']['counts']['claude_mac_sessions'],1)
            memory=root/'memory.sqlite'
            db=sqlite3.connect(memory)
            db.executescript('CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT);CREATE TABLE notes(rel TEXT PRIMARY KEY,title TEXT,text TEXT);')
            db.execute('INSERT INTO metadata VALUES (?,?)',('indexed_at','2026-11-23T00:04:01.239Z'))
            db.execute('INSERT INTO notes VALUES (?,?,?)',('memory/Origin.md','Origin','[[Target]] private-memory-body'))
            db.execute('INSERT INTO notes VALUES (?,?,?)',('memory/Target.md','Target','reference'))
            db.commit();db.close()
            (staged/'memory.sqlite').write_bytes(memory.read_bytes())
            fullpins={**hashes,'memory':hashlib.sha256(memory.read_bytes()).hexdigest()}
            fullbundle=root/'full.pyz';fullprepared=prepare_full(fullbundle,fullpins)
            self.assertEqual(fullprepared['sha256'],prepare_full(root/'full-copy.pyz',fullpins)['sha256'])
            fulljob=root/'full-job';fulljob.mkdir();fullout=fulljob/'out';fullout.mkdir()
            subprocess.run([sys.executable,str(fullbundle),'--source',str(staged),'--output',str(fullout/'knowledge.sqlite'),'--source-id','obsidian-full'],check=True,capture_output=True)
            coverage=json.loads((fullout/'projection-coverage.json').read_text())
            self.assertEqual(coverage['conversation_counts']['claude_mac_sessions'],1)
            self.assertEqual(coverage['projection']['counts']['memory_nodes'],2)
            with tarfile.open(fullout/'obsidian-full-projection.tar.gz','r:gz') as archive:
                fulltext='\n'.join(archive.extractfile(item).read().decode() for item in archive)
            self.assertNotIn('private-body-sentinel',fulltext)
            self.assertNotIn('private-memory-body',fulltext)
            self.assertIn('/?session=mac-'+sid+'-part-00001',fulltext)
            self.assertIn('/?memory=memory%2FOrigin.md',fulltext)
            with self.assertRaisesRegex(ValueError,'hash mismatch'):
                build(base,chatdb,macdb,oriondb,root/'bad.tar',{**hashes,'base':'0'*64})


if __name__=='__main__':unittest.main()
