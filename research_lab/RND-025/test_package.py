import unittest,tempfile,hashlib
from pathlib import Path
class Package(unittest.TestCase):
    def test_manifest(self):
        from verify import manifest
        with tempfile.TemporaryDirectory()as td:
            q=Path(td);p=q/'primary';p.write_bytes(b'a');s=hashlib.sha256(b'a').hexdigest()+'  primary\n';m=q/'SHA256SUMS';m.write_text(s);self.assertEqual(manifest(q),1);m.write_text(2*s)
            with self.assertRaises(ValueError):manifest(q)
            m.write_text(s);p.write_bytes(b'b')
            with self.assertRaisesRegex(ValueError,'primary'):manifest(q)
