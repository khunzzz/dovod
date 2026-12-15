import unittest,tempfile,hashlib
from pathlib import Path
class Integrity(unittest.TestCase):
    def test_extra(self):
        import verify
        with tempfile.TemporaryDirectory()as d:
            d=Path(d);p=d/'a';p.write_bytes(b'abc');f=d/'SHA256SUMS';h=hashlib.sha256(p.read_bytes()).hexdigest()+'  a\n';f.write_text(h)
            self.assertEqual(verify.manifest(d),1)
            f.write_text(h+h)
            with self.assertRaises(ValueError):verify.manifest(d)
            f.write_text(h);(d/'b').touch()
            with self.assertRaises(ValueError):verify.manifest(d)
    def test_mixed(self):
        import report
        from census import D,check
        from owned import read_rows
        import json
        pub=check(D/'official')[0];own=read_rows(json.loads((D/'archive.json').read_bytes()));report.combine(pub,own)
        pub[0]['acir_sha']=own[0]['acir_sha']
        with self.assertRaises(ValueError):report.combine(pub,own)
    def test_conflict(self):
        import report
        from census import D,check
        from owned import read_rows
        import json
        pub=check(D/'official')[0];own=read_rows(json.loads((D/'archive.json').read_bytes()));own[0]['source_sha']=own[-1]['source_sha']
        with self.assertRaises(ValueError):report.combine(pub,own)
