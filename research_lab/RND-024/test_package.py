import tempfile,unittest,hashlib
from pathlib import Path
class Package(unittest.TestCase):
    def test_manifest(self):
        from verify import manifest
        with tempfile.TemporaryDirectory() as td:
            d=Path(td);x=d/'doc';x.write_bytes(b'a');s=hashlib.sha256(b'a').hexdigest()+'  doc\n';m=d/'SHA256SUMS';m.write_text(s);self.assertEqual(manifest(d),1);m.write_text(s+s)
            with self.assertRaises(ValueError):manifest(d)
            m.write_text(s);x.write_bytes(b'b')
            with self.assertRaisesRegex(ValueError,'doc'):manifest(d)
