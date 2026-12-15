import unittest
class Partition(unittest.TestCase):
    def test_independent(self):
        import partition as p
        r=p.compute();self.assertEqual(r['full']['sizes'][-1],136);self.assertEqual(r['full']['merged'],0);self.assertGreater(r['no_add']['merged'],0);self.assertGreater(r['no_child']['merged'],0)
    def test_rebind(self):
        import partition as p,audit
        x=audit.read();x['programs'][0]['refs'][0]=x['programs'][1]['refs'][0]
        with self.assertRaises(ValueError):p.compute(x)
