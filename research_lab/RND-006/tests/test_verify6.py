import importlib.util,unittest,tempfile,hashlib
from pathlib import Path
class Verify(unittest.TestCase):
    def test_fail_closed(self):
        self.assertIsNotNone(importlib.util.find_spec('verify'))
        import verify as v
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);(p/'x').write_bytes(b'ok');line=hashlib.sha256(b'ok').hexdigest()+'  x\n';f=p/'SUM';f.write_text(line)
            self.assertEqual(v.check(f),{'x'});f.write_text(line*2)
            with self.assertRaises(ValueError):v.check(f)
            f.write_text(line);(p/'x').write_bytes(b'bad')
            with self.assertRaises(ValueError):v.check(f)
    def test_offline(self):
        self.assertIsNotNone(importlib.util.find_spec('verify'))
        import verify as v
        self.assertEqual(v.tables(),(15,4))
