import unittest,tempfile,hashlib
from pathlib import Path
class Bundle(unittest.TestCase):
    def test_manifest(self):
        from verify import manifest
        with tempfile.TemporaryDirectory() as td:
            d=Path(td);m=d/'SHA256SUMS';a=d/'item';a.write_bytes(b'abc');row=hashlib.sha256(a.read_bytes()).hexdigest()+'  item\n';m.write_text(row)
            self.assertEqual(manifest(d),1)
            m.write_text(row+row)
            with self.assertRaises(ValueError):manifest(d)
            m.write_text(row);a.write_bytes(b'other')
            with self.assertRaisesRegex(ValueError,'item'):manifest(d)
    def test_scopes(self):
        from report import summary
        s=summary();self.assertEqual((s['standard']['built'],s['control']['built']),(3,1));self.assertEqual(s['control']['runs'],32)
        self.assertEqual(s['not_attempted'],60)
    def test_wrong_mapping(self):
        import report
        a=report.receipt(); self.assertEqual(len(a),26)
        for t in (a[:-1],a[:1]+a[:-1],list(reversed(a))):
            with self.assertRaises(ValueError):report.verify_receipt(t)
