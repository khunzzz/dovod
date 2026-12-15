import unittest,tempfile,hashlib
from pathlib import Path
class Manifest(unittest.TestCase):
    def test_modified(self):
        from verify import manifest
        with tempfile.TemporaryDirectory()as tmp:
            d=Path(tmp);f=d/'doc';f.write_bytes(b'doc');line=hashlib.sha256(f.read_bytes()).hexdigest()+'  doc\n';p=d/'SHA256SUMS';p.write_text(line);self.assertEqual(manifest(d),1)
            p.write_text(line*2)
            with self.assertRaises(ValueError):manifest(d)
            p.write_text(line);f.write_bytes(b'altered')
            with self.assertRaisesRegex(ValueError,'doc'):manifest(d)
    def test_equation(self):
        import audit as a
        r,b,t=a.load()[0];eq=a.unpack(b,False);m,l,k=eq[0];eq[0]=(m,l,1)
        with self.assertRaises(ValueError):a.eval_point(eq,0,0,False)
