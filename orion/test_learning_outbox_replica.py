import base64
import hashlib
from pathlib import Path
import tempfile
import unittest

from learning_outbox_replica import handle


class ReplicaTest(unittest.TestCase):
    def test_roundtrip_inventory_and_tamper(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            data = b'learning record\n'
            digest = hashlib.sha256(data).hexdigest()
            key = 'candidate-' + 'a' * 24 + '-' + digest
            put = {'action': 'put', 'key': key, 'data': base64.b64encode(data).decode()}
            self.assertTrue(handle(root, put)['created'])
            self.assertFalse(handle(root, put)['created'])
            self.assertEqual(handle(root, {'action': 'list'})['keys'], [key])
            result = handle(root, {'action': 'get', 'key': key})
            self.assertEqual(base64.b64decode(result['data']), data)
            (root / key).write_bytes(b'changed')
            with self.assertRaises(ValueError):
                handle(root, {'action': 'verify', 'key': key})
            with self.assertRaises(ValueError):
                handle(root, put)
            with self.assertRaises(ValueError):
                handle(root, {'action': 'get', 'key': '../../other'})

    def test_bad_digest_and_extra_fields_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            key = 'review-' + 'a' * 24 + '-' + '0' * 64
            with self.assertRaises(ValueError):
                handle(root, {'action': 'put', 'key': key, 'data': 'YQ=='})
            with self.assertRaises(ValueError):
                handle(root, {'action': 'list', 'path': '/'})


if __name__ == '__main__':
    unittest.main()
