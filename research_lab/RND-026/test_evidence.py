import unittest,copy
class Evidence(unittest.TestCase):
    def test_tables(self):
        import audit as a
        self.assertEqual(a.rows('merge',8,8)[6],[8]*8)
        self.assertEqual(a.rows('swap',8,32)[0][8:],[0]*24)
    def test_corrupt(self):
        import audit as a
        q=a.load(('merge',8,8));a.check(('merge',8,8),q);x=copy.deepcopy(q);x['word_proof']['tables']['6'][0]^=1
        with self.assertRaises(ValueError):a.check(('merge',8,8),x)
        y=copy.deepcopy(q);y['word_proof']['spectrum']['1']='0'
        with self.assertRaises(ValueError):a.check(('merge',8,8),y)
    def test_manifest(self):
        from verify import manifest
        import hashlib,tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory()as td:
            d=Path(td);p=d/'file';p.write_bytes(b'a');s=hashlib.sha256(b'a').hexdigest()+'  file\n';f=d/'SHA256SUMS';f.write_text(s);self.assertEqual(manifest(d),1);f.write_text(s+s)
            with self.assertRaises(ValueError):manifest(d)
            f.write_text(s);p.write_bytes(b'b')
            with self.assertRaisesRegex(ValueError,'file'):manifest(d)
