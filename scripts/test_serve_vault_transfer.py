#!/usr/bin/env python3
import json
from pathlib import Path
import tempfile
import threading
import unittest
from http.server import HTTPServer
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from serve_vault_transfer import Vault, handler


class TransferTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        root=Path(self.tmp.name)/'vault';root.mkdir();(root/'Notes').mkdir()
        (root/'Notes'/'real.md').write_text('Evidence in a real file.\n')
        (root/'Notes'/'ignored.png').write_bytes(b'image')
        (root/'.hidden.md').write_text('hidden')
        outside=Path(self.tmp.name)/'outside.md';outside.write_text('outside')
        (root/'Notes'/'escape.md').symlink_to(outside)
        self.vault=Vault(root.resolve());self.addCleanup(self.vault.close)
        self.server=HTTPServer(('127.0.0.1',0),handler(self.vault,'a'*64))
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.addCleanup(self.server.server_close);self.addCleanup(self.server.shutdown)

    def get(self,path,params,token='a'*64):
        url='http://127.0.0.1:'+str(self.server.server_port)+path+'?'+urlencode(params)
        with urlopen(Request(url,headers={'Authorization':'Bearer '+token}),timeout=2) as r:return r.read()

    def test_authenticated_listing_and_file_read(self):
        listing=json.loads(self.get('/list',{'path':'Notes','offset':0,'limit':200}))
        self.assertEqual([x['name'] for x in listing['entries']],['real.md'])
        self.assertEqual(self.get('/read',{'path':'Notes/real.md'}),b'Evidence in a real file.\n')
        for path in ('../outside.md','Notes/escape.md','.hidden.md'):
            with self.assertRaises(HTTPError):self.get('/read',{'path':path})
        with self.assertRaises(HTTPError) as error:self.get('/list',{'path':'','offset':0,'limit':20},token='b'*64)
        self.assertEqual(error.exception.code,403)


if __name__=='__main__':unittest.main()
