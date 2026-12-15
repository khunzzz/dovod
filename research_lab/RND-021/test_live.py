import unittest
class Live(unittest.TestCase):
    def test_corrupt(self):
        import live
        q=live.refs();k=sorted(q)[0];entry=q[k];live.validate(k,entry)
        entry['composition_replay']['checks'][0]['coefficients'][0]+=1
        with self.assertRaises(ValueError):live.validate(k,entry)
    def test_scope(self):
        import live
        a=live.refs();self.assertEqual(len(a),24)
        with self.assertRaises(ValueError):live.validate('other',next(iter(a.values())))
    def test_tamper(self):
        import verify as v,hashlib,tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory()as td:
            p=Path(td);f=p/'a';f.write_bytes(b'xx');s=hashlib.sha256(b'xx').hexdigest()+'  a\n';m=p/'SHA256SUMS';m.write_text(s);self.assertEqual(v.manifest(p),1);f.write_bytes(b'yy')
            with self.assertRaisesRegex(ValueError,'a'):v.manifest(p)
