import unittest
import tempfile
from pathlib import Path


class Archive(unittest.TestCase):
    def test_inventory(self):
        import verify as v
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);(p/'a').write_bytes(b'x');row=v.sha(b'x')+'  a\n'
            m=p/'SHA256SUMS';m.write_text(row);self.assertEqual(v.inventory(p),1)
            m.write_text(row+row)
            with self.assertRaisesRegex(ValueError,'duplicate'):v.inventory(p)
            m.write_text(row);(p/'b').symlink_to(p/'a')
            with self.assertRaisesRegex(ValueError,'symlink'):v.inventory(p)

    def test_frozen_code(self):
        import verify as v
        self.assertEqual(v.structural()['maximum'],2460)
