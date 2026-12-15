import csv
import io
import json
import unittest


class Result(unittest.TestCase):
    def test_readback(self):
        import report
        blobs=report.make()
        rows=list(csv.DictReader(io.StringIO(blobs['programs.csv'].decode())))
        slots=list(csv.DictReader(io.StringIO(blobs['targets.csv'].decode())))
        self.assertEqual(len({r['id']for r in rows}),161)
        self.assertEqual(len({(r['id'],r['function'],r['witness']) for r in slots}),1626)
        self.assertEqual(sum(r['status']=='unknown'for r in slots),1112)
        self.assertTrue(all(r['bound']=='1' for r in slots if r['status']=='unknown'))
        self.assertEqual(sum(int(r['warned'])for r in rows),50)
        self.assertEqual(sum(int(r['main_verified'])for r in rows),261)
        self.assertEqual(sum(int(r['main_total'])for r in rows),373)
        self.assertEqual(sum(int(r['all_verified'])for r in rows),514)
        self.assertEqual(sum(int(r['all_total'])for r in rows),1626)
        self.assertEqual(len(json.loads(blobs['inputs.json'])),417)

    def test_inventory(self):
        import verify,tempfile,hashlib
        from pathlib import Path
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            p=root/'a'
            p.write_bytes(b'A')
            m=root/'SHA256SUMS'
            text=hashlib.sha256(b'A').hexdigest()+'  a\n'
            m.write_text(text)
            self.assertEqual(verify.inventory(root),1)
            m.write_text(text+text)
            with self.assertRaises(ValueError):verify.inventory(root)
            m.write_text(text)
            p.unlink();p.symlink_to(m)
            with self.assertRaises(ValueError):verify.inventory(root)
