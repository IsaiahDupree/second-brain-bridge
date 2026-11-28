import base64
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from learning_evidence_replica import handle


class LearningEvidenceReplicaTests(unittest.TestCase):
    def test_real_files_are_idempotent_verified_and_recoverable(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve()
            receipt={'format':'chatgpt-archive-learning-reference-v1','conversation_id':'01234567-0123-0123-0123-0123456789ab',
                     'message_id':'message-1','kind':'lesson','start_offset':12,'source':'excerpt','coverage':'excerpt','role':'user','excerpt_sha256':'a'*64}
            raw=(json.dumps(receipt,indent=2)+'\n').encode();key=hashlib.sha256(raw).hexdigest()
            request={'action':'put','id':key,'data':base64.b64encode(raw).decode()}
            self.assertTrue(handle(root,request)['created'])
            self.assertFalse(handle(root,request)['created'])
            self.assertEqual(base64.b64decode(handle(root,{'action':'get','id':key})['data']),raw)
            self.assertTrue(handle(root,{'action':'verify','id':key})['verified'])
            with self.assertRaisesRegex(ValueError,'fields'):handle(root,{'action':'verify','id':key,'path':'/etc/passwd'})
            altered={**receipt,'excerpt':'not allowed'};bad=json.dumps(altered).encode();badkey=hashlib.sha256(bad).hexdigest()
            with self.assertRaisesRegex(ValueError,'schema'):handle(root,{'action':'put','id':badkey,'data':base64.b64encode(bad).decode()})
            (root/(key+'.json')).write_bytes(b'tampered')
            with self.assertRaisesRegex(ValueError,'hash mismatch'):handle(root,{'action':'verify','id':key})


if __name__=='__main__':unittest.main()
