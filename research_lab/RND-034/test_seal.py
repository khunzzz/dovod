import tempfile
from pathlib import Path
import hashlib
import unittest


class Seal(unittest.TestCase):
    def test_inventory(self):
        import verify
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);f=p/'file';f.write_bytes(b'a')
            m=p/'SHA256SUMS';line=hashlib.sha256(b'a').hexdigest()+'  file\n'
            m.write_text(line)
            self.assertEqual(verify.inventory(p),1)
            m.write_text(line*2)
            with self.assertRaisesRegex(ValueError,'manifest'):verify.inventory(p)
            m.write_text(line);f.unlink();f.symlink_to(m)
            with self.assertRaisesRegex(ValueError,'symlink'):verify.inventory(p)

    def test_counts(self):
        import verify
        result=verify.archive()
        self.assertEqual(result['classes'],118)
        self.assertEqual(result['pairs'],{'equal':4572,'different':98559})
        self.assertEqual(result['programs'],40)
