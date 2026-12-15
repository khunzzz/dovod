from pathlib import Path
import hashlib
import tempfile
import unittest


class Package(unittest.TestCase):
    def test_inventory(self):
        import verify
        with tempfile.TemporaryDirectory() as td:
            d=Path(td)
            p=d/'x'
            p.write_bytes(b'source')
            h=hashlib.sha256(p.read_bytes()).hexdigest()
            manifest=d/'SHA256SUMS'
            line=h+'  x\n'
            manifest.write_text(line)
            self.assertEqual(verify.inventory(d),1)
            manifest.write_text(2*line)
            with self.assertRaisesRegex(ValueError,'manifest'):
                verify.inventory(d)
            manifest.write_text(line)
            p.write_bytes(b'other')
            with self.assertRaisesRegex(ValueError,'x'):
                verify.inventory(d)
            p.unlink()
            p.symlink_to(manifest)
            with self.assertRaisesRegex(ValueError,'symlink'):
                verify.inventory(d)

    def test_grid(self):
        import verify
        a=verify.evidence()
        self.assertEqual(a['functions'],83)
        self.assertEqual(a['index'],dict(texts=271,artifacts=257,acir=247))
        self.assertEqual(a['ordered'],144)
        self.assertEqual(a['identity'],14)
