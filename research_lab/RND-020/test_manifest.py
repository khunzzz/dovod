import unittest
class Pack(unittest.TestCase):
    def test_stamp(self):
        import tempfile,hashlib,verify as v
        from pathlib import Path
        with tempfile.TemporaryDirectory()as tmp:
            d=Path(tmp);m=d/'SHA256SUMS';f=d/'doc';f.write_bytes(b'1');s=hashlib.sha256(b'1').hexdigest()+'  doc\n';m.write_text(s);self.assertEqual(v.manifest(d),1)
            m.write_text(s*2)
            with self.assertRaises(ValueError):v.manifest(d)
            m.write_text(s);f.write_bytes(b'2')
            with self.assertRaisesRegex(ValueError,'doc'):v.manifest(d)
