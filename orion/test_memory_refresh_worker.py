import hashlib
import importlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest


class MemoryRefreshWorkerTest(unittest.TestCase):
    def test_registry_pins_and_source_bounds(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve();package=root/'workers';package.mkdir();(package/'__init__.py').write_text('')
            origin=Path(__file__).parent
            for name in ('knowledge_worker.py','memory_refresh_worker.py','check_private_acl.ps1'):shutil.copyfile(origin/name,package/name)
            bundle=root/'refresh.pyz';bundle.write_bytes(b'bounded bundle')
            python=root/'python';python.write_bytes(b'interpreter identity')
            token=root/'token';token.write_text('a'*64)
            sha=lambda path:hashlib.sha256(path.read_bytes()).hexdigest()
            checker=package/'check_private_acl.ps1';registry=root/'registry.json'
            entry={'bundle_path':str(bundle),'bundle_sha256':sha(bundle),'python_path':str(python),'python_sha256':sha(python),
                   'token_path':str(token),'port':58422,'handler_sha256':sha(package/'memory_refresh_worker.py'),
                   'acl_checker_path':str(checker),'acl_checker_sha256':sha(checker)}
            registry.write_text(json.dumps({'schema_version':'1.0','sources':{'owner-memory':entry}}))
            old={name:os.environ.get(name) for name in ('ORION_MEMORY_REFRESH_REGISTRY','ORION_KNOWLEDGE_ACL_CHECKER_SHA256')}
            sys.path.insert(0,str(root));os.environ['ORION_MEMORY_REFRESH_REGISTRY']=str(registry);os.environ['ORION_KNOWLEDGE_ACL_CHECKER_SHA256']=sha(checker)
            try:
                worker=importlib.import_module('workers.memory_refresh_worker')
                params={'source_id':'owner-memory','registry_sha256':sha(registry),'bundle_sha256':sha(bundle)}
                normalized,profile,vram=worker.validate(params,root)
                self.assertEqual((normalized['timeout_sec'],profile,vram),(1800,'cpu-heavy',0))
                with self.assertRaises(ValueError):worker.validate({**params,'port':1234},root)
                with self.assertRaises(ValueError):worker.validate({**params,'timeout_sec':3601},root)
                with self.assertRaises(ValueError):worker.validate({**params,'registry_sha256':'0'*64},root)
                bundle.write_bytes(b'changed')
                with self.assertRaisesRegex(ValueError,'bundle hash mismatch'):worker.validate(params,root)
            finally:
                sys.path.remove(str(root))
                for name in list(sys.modules):
                    if name=='workers' or name.startswith('workers.'):del sys.modules[name]
                for name,value in old.items():
                    if value is None:os.environ.pop(name,None)
                    else:os.environ[name]=value


if __name__=='__main__':unittest.main()
