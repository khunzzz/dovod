import unittest,copy
class Evidence(unittest.TestCase):
    def test_midpoint(self):
        import audit as a
        r=a.load('sum_even_8');a.check('even',8,r);v=copy.deepcopy(r);v['carry_proof']['layers'][3]['support'][2]='999'
        with self.assertRaises(ValueError):a.check('even',8,v)
    def test_role(self):
        import audit as a
        r=a.load('sum_even_8');r['programs'][0]['circuits'][0]['targets'].pop()
        with self.assertRaises(ValueError):a.check('even',8,r)
    def test_boundary(self):
        import audit as a
        r=a.load('sum_edge_128');r['carry_proof']['equal_pairs']='0'
        with self.assertRaises(ValueError):a.check('edge',128,r)
    def test_manifest(self):
        import verify,tempfile,hashlib
        from pathlib import Path
        with tempfile.TemporaryDirectory()as td:
            p=Path(td);(p/'tmp').write_bytes(b'x');s=hashlib.sha256(b'x').hexdigest()+'  tmp\n';f=p/'SHA256SUMS';f.write_text(s);self.assertEqual(verify.manifest(p),1);f.write_text(s+s)
            with self.assertRaises(ValueError):verify.manifest(p)
