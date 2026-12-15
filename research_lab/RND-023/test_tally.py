import unittest,copy
class Counts(unittest.TestCase):
    def test_keys(self):
        import tally as t
        q=t.read();self.assertEqual(len(q),24);t.score(q);q.pop('07_sample_comptime')
        with self.assertRaises(ValueError):t.score(q)
    def test_missing(self):
        import tally as t
        q=t.read();q['13_sample']['programs'][0]['circuits'][0]['targets'].pop()
        with self.assertRaises(ValueError):t.score(q)
    def test_status(self):
        import tally as t
        q=t.read();q['49_sample']['summary']['verified']+=1
        with self.assertRaises(ValueError):t.score(q)
    def test_order(self):
        import tally as t
        q=t.read();before=t.score(q);q['11_sample_comptime']['programs'][0]['circuits'][0]['targets'].reverse();self.assertEqual(t.score(q),before)
