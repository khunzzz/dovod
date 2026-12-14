import unittest,importlib.util
class Balance(unittest.TestCase):
    def test_cost(self):
        self.assertTrue(importlib.util.find_spec('balance6'))
        import balance6 as b
        d=b.recount();self.assertEqual(len(d['pairs']),72)
        for r in d['pairs']:
            self.assertEqual(r['overlap']-r['inflation']-r['extra'],r['delta'])
            self.assertEqual(r['union_gain']-r['extra'],r['delta'])
        self.assertEqual(sum(r['count'] for r in d['effects']),72)
        self.assertEqual(sum(r['pairs'] for r in d['structure']),72)
        self.assertEqual(len(d['latency']),1728)
        from itertools import product
        self.assertEqual({tuple(r[k] for k in ('phase','cpus','series','block','key')) for r in d['latency']},set(product(('cold','warm'),(1,2),range(3),range(6),range(24))))
