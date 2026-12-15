import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


class Release(unittest.TestCase):
    def test_duplicate(self):
        import verify, journal
        with TemporaryDirectory() as d:
            root=Path(d);(root/'a').write_bytes(b'1')
            row=journal.sha(b'1')+'  a\n';m=root/'SHA256SUMS';m.write_text(row)
            verify.inventory(root)
            m.write_text(row+row)
            with self.assertRaisesRegex(ValueError,'duplicate'):verify.inventory(root)
            m.write_text(row);(root/'b').symlink_to(m)
            with self.assertRaisesRegex(ValueError,'symlink'):verify.inventory(root)

    def test_archive(self):
        import verify
        import json
        out=verify.products()
        s=json.loads(out['summary.json'])
        self.assertEqual(s['versions']['unique_triples'],789)
        self.assertEqual(s['policies']['hint']['distinct'],48)
        self.assertEqual(len(out['distribution.csv'].splitlines()),9365)
