import hashlib
from pathlib import Path
import tempfile
import unittest

from build_index import build
from query_repository_batches import run


class BatchQueryTest(unittest.TestCase):
    def test_search_read_and_partial_failure_across_real_indexes(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory).resolve();batches=[]
            for number in (0,5):
                source=root/f'source{number}';source.mkdir();(source/(str(number)*64+'.md')).write_text(f'# project {number}\n\nEngineering diagram and notes.\n')
                output=root/f'repository-index-batch{number}';output.mkdir();db=output/'knowledge.sqlite';build(source,db,f'orion-repos-{number}')
                batches.append({'batch':number,'sha256':hashlib.sha256(db.read_bytes()).hexdigest(),'note_count':1})
            search={'action':'search','batches':batches,'terms':['engineering'],'limit':5}
            result=run(root,search)
            self.assertEqual({x['batch'] for x in result['results']},{0,5})
            self.assertTrue(all(s['status']=='available' for s in result['batches']))
            found=result['results'][1];chosen=next(b for b in batches if b['batch']==found['batch'])
            read=run(root,{'action':'read','batches':[chosen],'id':found['id'],'offset':0,'limit':1000})
            self.assertIn('Engineering diagram',read['body'])
            (root/'repository-index-batch5'/'knowledge.sqlite').unlink()
            partial=run(root,search)
            self.assertEqual([s['status'] for s in partial['batches']],['available','unavailable'])
            self.assertEqual(len(partial['results']),1)
            with self.assertRaises(ValueError):run(root,{**search,'terms':['../bad']})
            with self.assertRaises(ValueError):run(root,{**search,'batches':[batches[0],batches[0]]})


if __name__=='__main__':unittest.main()
