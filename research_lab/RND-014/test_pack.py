import unittest
from pathlib import Path
import tempfile,hashlib
class Pack(unittest.TestCase):
    def test_manifest(self):
        from verify import manifest
        with tempfile.TemporaryDirectory() as local:
            d=Path(local);f=d/'a';f.write_bytes(b'abc');h=hashlib.sha256(b'abc').hexdigest()+'  a\n'
            (d/'SHA256SUMS').write_text(h);self.assertEqual(manifest(d),1)
            (d/'SHA256SUMS').write_text(h+h)
            with self.assertRaises(ValueError):manifest(d)
            (d/'SHA256SUMS').write_text(h);f.write_bytes(b'wrong')
            with self.assertRaisesRegex(ValueError,'a'):manifest(d)
