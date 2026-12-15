import unittest,tempfile,hashlib
from pathlib import Path
class Bundle(unittest.TestCase):
    def test_manifest(self):
        from verify import manifest
        with tempfile.TemporaryDirectory() as td:
            d=Path(td);p=d/'x';p.write_bytes(b'abc');m=d/'SHA256SUMS'
            line=hashlib.sha256(b'abc').hexdigest()+'  x\n';m.write_text(line)
            self.assertEqual(manifest(d),1)
            m.write_text(line+line)
            with self.assertRaises(ValueError):manifest(d)
            m.write_text(line);p.write_bytes(b'other')
            with self.assertRaisesRegex(ValueError,'x'):manifest(d)
