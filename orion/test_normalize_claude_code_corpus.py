import json,tempfile,unittest
from pathlib import Path
from normalize_claude_code_corpus import run

class CorpusTests(unittest.TestCase):
    def test_real_jsonl_is_normalized_and_partial_coverage_reported(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);projects=root/'projects';projects.mkdir();folder=projects/'project';folder.mkdir()
            session=folder/'01234567-0123-0123-0123-0123456789ab.jsonl'
            events=[{'type':'user','message':{'role':'user','content':'Find the pump design.'}},
                    {'type':'assistant','message':{'role':'assistant','content':[{'type':'thinking','thinking':'do not index'},{'type':'text','text':'Use a grounded source.'},{'type':'tool_use','name':'Bash','input':{'command':'do not index'}}]}},
                    {'type':'user','message':{'role':'user','content':[{'type':'tool_result','content':'do not index'}]}}]
            session.write_text(''.join(json.dumps(e)+'\n' for e in events))
            invalid=folder/'11234567-0123-0123-0123-0123456789ab.jsonl';invalid.write_text('{bad json}\n')
            (folder/'21234567-0123-0123-0123-0123456789ab.jsonl').symlink_to(session)
            out=root/'vault';report=root/'receipt.json';result=run(projects,out,'orion',report)
            self.assertEqual(result['counts'],{'discovered':2,'indexed':1,'messages':2,'skipped':1,'skipped_links':1})
            note=next(out.glob('*.md')).read_text()
            self.assertIn('Find the pump design.',note);self.assertIn('Use a grounded source.',note)
            self.assertNotIn('do not index',note);self.assertIn('Metadata: `',note)
            self.assertEqual(json.loads(report.read_text())['counts']['skipped'],1)
            with self.assertRaises(ValueError):run(projects,out,'orion',root/'other.json')

    def test_chunked_corpus_reports_sessions_and_parts_separately(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);projects=root/'projects';projects.mkdir();folder=projects/'project';folder.mkdir()
            session=folder/'01234567-0123-0123-0123-0123456789ab.jsonl'
            session.write_text(json.dumps({'type':'user','message':{'role':'user','content':'large ' + ('x'*3400000) + ' end'}})+'\n')
            report=root/'report.json';out=root/'vault'
            result=run(projects,out,'mac',report,chunked=True)
            self.assertEqual(result['counts']['indexed'],1)
            self.assertEqual(result['counts']['messages'],1)
            self.assertGreater(result['counts']['parts'],1)
            receipt=json.loads(report.read_text())
            self.assertEqual(len(receipt['records'][0]['notes']),result['counts']['parts'])
            self.assertEqual(len(list(out.glob('*.md'))),result['counts']['parts'])

if __name__=='__main__':unittest.main()
