import unittest
from fractions import Fraction
class Mix(unittest.TestCase):
    def test_small(self):
        import mix
        r=mix.law([(1,1),(1,2),(0,1)])
        from itertools import product
        sums=list(map(sum,product((0,1),(0,1,1),(1,))))
        self.assertEqual(r['ways'],[sums.count(i) for i in range(4)])
        self.assertEqual(r['expectation'],str(Fraction(sum(sums),len(sums))))
        self.assertEqual(r['minimum'],min(sums))
        self.assertEqual(r['maximum'],3)
    def test_total(self):
        import mix
        for bad in [[],[(0,0)],[(1,-1)],[(0,True)]]:
            with self.assertRaises(ValueError):mix.law(bad)
    def test_weights(self):
        import mix
        triples=[(1,1),(0,1),(2,1),(1,0)]
        r=mix.law(triples)
        self.assertEqual(r['ways'],[0,2,3,1,0]);self.assertEqual(r['total'],6)
