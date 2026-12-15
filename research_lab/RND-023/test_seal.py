import unittest,tempfile,hashlib
from pathlib import Path
class Seal(unittest.TestCase):
    def test_manifest(self):
        from verify import manifest
        with tempfile.TemporaryDirectory()as td:
            d=Path(td);f=d/'item';f.write_bytes(b'ok');h=hashlib.sha256(b'ok').hexdigest()+'  item\n';s=d/'SHA256SUMS';s.write_text(h);self.assertEqual(manifest(d),1);s.write_text(h+h)
            with self.assertRaises(ValueError):manifest(d)
            s.write_text(h);f.write_bytes(b'bad')
            with self.assertRaisesRegex(ValueError,'item'):manifest(d)
