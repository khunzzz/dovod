import unittest,tempfile,hashlib
from pathlib import Path
class Pack(unittest.TestCase):
    def test_damage(self):
        import verify as v
        with tempfile.TemporaryDirectory()as tmp:
            d=Path(tmp);f=d/'note';m=d/'SHA256SUMS';f.write_bytes(b'k');s=hashlib.sha256(b'k').hexdigest()+'  note\n';m.write_text(s);self.assertEqual(v.inventory(d),1);m.write_text(s+s)
            with self.assertRaises(ValueError):v.inventory(d)
            m.write_text(s);f.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'note'):v.inventory(d)
    def test_pin(self):
        import joint as j
        for k in (9,11,18):
            with self.assertRaises(ValueError):j.bundle(k,b'changed')
    def test_representatives(self):
        import joint as j,summary as s
        records=j.join();a,b,first=s.split(records);_,_,reverse=s.split(records[::-1]);self.assertEqual(first,reverse);self.assertEqual(len(first),len({(r['main'],r['graph'])for r in a}))
