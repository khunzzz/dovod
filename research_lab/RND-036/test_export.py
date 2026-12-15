import unittest
import tempfile
from pathlib import Path


class Export(unittest.TestCase):
    def test_no_clobber(self):
        import verify
        with tempfile.TemporaryDirectory() as tmp:
            dest=Path(tmp)/'out'
            verify.export(dest,{'a.csv':b'test'})
            with self.assertRaises(FileExistsError):verify.export(dest,{'a.csv':b'other'})
            self.assertEqual((dest/'a.csv').read_bytes(),b'test')

    def test_ceilings(self):
        import verify
        import json
        out=verify.products()
        summary=json.loads(out['summary.json'])
        self.assertEqual(summary['all']['coordinates'],373)
        self.assertEqual(summary['distinct']['coordinates'],371)
        self.assertEqual(summary['standard']['programs'],153)
        self.assertEqual(summary['032']['ceilings']['count']['masks'],14)
        self.assertEqual(len(out['positions.csv'].splitlines()),374)
