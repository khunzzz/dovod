import unittest
class Owned(unittest.TestCase):
    def test_projection(self):
        import owned,json
        z=json.loads((owned.D/'archive.json').read_bytes());owned.read_rows(z);rows=z['rows'];self.assertEqual(len(rows),156)
        self.assertEqual(len(set(r['id']for r in rows)),156)
        self.assertEqual(sum(r['state']=='partial_then_repeat' for r in rows),1)
        self.assertEqual(sum(r['origin']=='own_from_arguments' for r in rows),4)
    def test_digest(self):
        import owned
        with self.assertRaises(ValueError):owned.decode('bad')
    def test_missing(self):
        import owned
        import json
        p=json.loads((owned.D/'archive.json').read_bytes());p['rows'].pop()
        with self.assertRaises(ValueError):owned.read_rows(p)
