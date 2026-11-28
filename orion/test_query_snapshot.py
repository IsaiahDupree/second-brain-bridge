import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from build_index import build
from query_snapshot import search


class QuerySnapshotTests(unittest.TestCase):
    def test_bounded_real_job_search_checks_job_and_artifact_identity(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d).resolve(); source = root / 'source'; source.mkdir()
            (source / 'Node.md').write_text('# Turbine node\n\nA compressor diagram and its source.\n')
            jobs = root / 'jobs'; jobs.mkdir(); job_id = 'wrk_' + 'a' * 32
            job = jobs / job_id; job.mkdir(); out = job / 'out'; out.mkdir()
            index = out / 'knowledge.sqlite'; build(source, index, 'obsidian-full')
            sha = hashlib.sha256(index.read_bytes()).hexdigest()
            record = {'job_id':job_id, 'status':'succeeded', 'job_type':'knowledge.vault_index',
                      'params':{'vault_id':'obsidian-full'}, 'artifacts':[{'name':'knowledge.sqlite','sha256':sha,'bytes':index.stat().st_size}]}
            (job / 'job.json').write_text(json.dumps(record))
            request = {'job_id':job_id,'source_id':'obsidian-full','sha256':sha,'terms':['compressor'],'limit':5}
            result = search(jobs,request)
            self.assertEqual(result['note_count'],1)
            self.assertEqual(result['results'][0]['relative_path'],'Node.md')
            with self.assertRaisesRegex(ValueError,'bounds'):
                search(jobs,{**request,'terms':['compressor OR *']})
            with self.assertRaisesRegex(ValueError,'manifest'):
                search(jobs,{**request,'sha256':'0'*64})
            record['status']='running';(job/'job.json').write_text(json.dumps(record))
            with self.assertRaisesRegex(ValueError,'job identity'):
                search(jobs,request)
            record['status']='succeeded';(job/'job.json').write_text(json.dumps(record))
            with index.open('ab') as f:f.write(b'changed')
            with self.assertRaisesRegex(ValueError,'artifact hash'):
                search(jobs,request)


if __name__ == '__main__':
    unittest.main()
