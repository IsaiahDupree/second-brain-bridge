import hashlib,json,tempfile,unittest
from pathlib import Path
from rebind_index_checker import rebind


class RebindTests(unittest.TestCase):
    def test_only_checker_paths_change_and_mismatched_security_pins_fail(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();checker=root/'checker';handler=root/'handler';checker.write_bytes(b'checker');handler.write_bytes(b'handler')
            sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
            old={'schema_version':'1.0','vaults':{'one':{'acl_checker_path':'old','acl_checker_sha256':sha(checker),'handler_sha256':sha(handler),'source_root':'preserve'},'two':{'acl_checker_path':'old','acl_checker_sha256':sha(checker),'handler_sha256':sha(handler),'builder_sha256':'preserve'}}}
            registry=root/'registry.json';registry.write_text(json.dumps(old));before=sha(registry)
            handler.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'security pins'):rebind(registry,checker,handler,before,root/'bad.jsonl')
            self.assertEqual(sha(registry),before);handler.write_bytes(b'handler')
            result=rebind(registry,checker,handler,before,root/'receipt.jsonl');now=json.loads(registry.read_text())
            for key,value in old['vaults'].items():self.assertEqual(now['vaults'][key],{**value,'acl_checker_path':str(checker)})
            self.assertEqual(result['registry_sha256'],sha(registry));self.assertEqual(result['rebound_entries'],2)


if __name__=='__main__':unittest.main()
