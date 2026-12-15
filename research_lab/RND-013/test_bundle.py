import unittest, tempfile, hashlib
from pathlib import Path

class Bundle(unittest.TestCase):
    def test_file_set(self):
        import verify
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)
            def put(name, content): (path/name).write_bytes(content)
            put('item',b'abc')
            row=hashlib.sha256(b'abc').hexdigest().encode()+b'  item\n'
            put('SHA256SUMS',row)
            self.assertEqual(verify.files(path),1)
            put('SHA256SUMS',row+row)
            with self.assertRaises(ValueError):verify.files(path)
            put('SHA256SUMS',row)
            put('more',b'0')
            with self.assertRaises(ValueError):verify.files(path)
            (path/'more').unlink()
            put('item',b'abd')
            with self.assertRaisesRegex(ValueError,'item'):verify.files(path)
    def test_repeated_output(self):
        import verify, domains
        x=domains.load(); verify.link(x)
        row,=[r for r in x if 'separate' in r['logs']]
        row['items'][0]['separate']+=1
        with self.assertRaises(ValueError):verify.link(x)
