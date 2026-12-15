import tempfile,unittest,hashlib
from pathlib import Path
class Manifest(unittest.TestCase):
    def test_files(self):
        from verify import manifest
        with tempfile.TemporaryDirectory()as t:
            d=Path(t);m=d/'SHA256SUMS';f=d/'abc';f.write_bytes(b'x');s=hashlib.sha256(b'x').hexdigest()+'  abc\n';m.write_text(s);self.assertEqual(manifest(d),1)
            m.write_text(s+s)
            with self.assertRaises(ValueError):manifest(d)
            m.write_text(s);f.write_bytes(b'y')
            with self.assertRaisesRegex(ValueError,'abc'):manifest(d)
    def test_values(self):
        from verify import values
        self.assertEqual(values('0,0,13\n0,1,15\n'),[[13,15]])
        with self.assertRaises(ValueError):values('0,1,15\n')
